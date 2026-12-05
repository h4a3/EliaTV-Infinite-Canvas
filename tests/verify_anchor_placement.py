# -*- coding: utf-8 -*-
"""验证「右键在画布上建节点 → 节点就生成在你点的那个位置」。

流程：真实浏览器打开一张空画布 → 在指定屏幕坐标右键 → 菜单里选「添加节点 → 视频」，
然后把新节点的 flow 坐标与「点击点换算出的 flow 坐标」比对。

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑（里面装了 playwright + chromium）。
"""
import json
import pathlib
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

# 画布网格间距，必须与 frontend/src/canvasLayout.ts 的 GRID_SIZE 同源。
# 网格吸附是**固定开启**的（用户要求，没有开关），而 React Flow 的
# screenToFlowPosition() 会把传入的点按 snapGrid 吸附后再返回 ——
# 于是「右键菜单建节点」拿到的锚点本身就是网格点。
# 所以落点的正确判据不是「与点击点完全相等」，而是
#   ① 落在点击点最近的网格点上（偏差 < 半格 = 13px，即「没有瞬移」）；
#   ② 且坐标确实是 GRID_SIZE 的整数倍（证明吸附生效，而不是碰巧接近）。
def _grid_size() -> int:
    """从源码里读真实网格常量（2026-10-25 修）。

    以前这里写死 26（早期 React Flow snapGrid 的值），
    而代码里的真实常量是 frontend/src/canvasLayout.ts 的 `GRID_SIZE = 16`
    → 拿 26 去判「是不是网格点」永远判 false，看起来像吸附没生效。
    """
    src = pathlib.Path(__file__).resolve().parent.parent / "frontend" / "src" / "canvasLayout.ts"
    try:
        for line in src.read_text(encoding="utf-8").splitlines():
            if "export const GRID_SIZE" in line and "=" in line:
                return int(line.split("=")[1].split(";")[0].strip())
    except Exception:  # noqa: BLE001
        pass
    return 16


GRID_SIZE = _grid_size()
HALF_GRID = GRID_SIZE / 2


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def create_canvas() -> str:
    return api("POST", "/api/canvases", {"name": "落点验证（可删）"})["id"]


def graph(cid: str):
    return api("GET", f"/api/canvases/{cid}/graph")


def transform(pg):
    """读 React Flow 的画布原点与缩放，用来把屏幕坐标换算成 flow 坐标。"""
    return pg.evaluate("""() => {
      const vp = document.querySelector('.react-flow__viewport')
      const pane = document.querySelector('.react-flow__pane').getBoundingClientRect()
      const m = new DOMMatrixReadOnly(getComputedStyle(vp).transform)
      return { tx: m.m41, ty: m.m42, z: m.a, paneX: pane.x, paneY: pane.y }
    }""")


def screen_to_flow(t, cx, cy):
    return ((cx - t["paneX"] - t["tx"]) / t["z"], (cy - t["paneY"] - t["ty"]) / t["z"])


def flow_to_screen(t, fx, fy):
    return (t["paneX"] + fx * t["z"] + t["tx"], t["paneY"] + fy * t["z"] + t["ty"])


def add_and_wait(pg, cx, cy, label, before_ids, cid):
    """右键建节点并返回 (新节点, 点击点换算的 flow 坐标, 变换)"""
    t = transform(pg)
    want = screen_to_flow(t, cx, cy)
    right_click_add(pg, cx, cy, label)
    new = [n for n in graph(cid)["nodes"] if n["id"] not in before_ids]
    return (new[0] if new else None), want


def canvas_center(pg):
    return pg.evaluate("""() => {
      const r = document.querySelector('.react-flow').getBoundingClientRect()
      return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
    }""")


def rightmost_pane_point(pg, y_ratio=0.35):
    """pane 上最靠右的可点位置（右侧可能被 AI 侧栏等浮层挡着）。

    用途：验证「贴着可视区右边缘右键」时节点不再被瞬移走 ——
    580 宽的视频节点在这个位置根本塞不进剩余空间。
    返回的点会再用 elementFromPoint 校验一次，确保真的落在 pane 上
    （不能只是减去一个固定像素，否则可能正好滑到侧栏底下）。
    """
    return pg.evaluate("""(yr) => {
      const pane = document.querySelector('.react-flow__pane').getBoundingClientRect()
      const isPane = (x, y) => {
        const el = document.elementFromPoint(x, y)
        return !!(el && el.classList && el.classList.contains('react-flow__pane'))
      }
      for (let yOff = 0; yOff < pane.height * 0.5; yOff += 20) {
        for (const dy of [yOff, -yOff]) {
          const y = pane.y + pane.height * yr + dy
          if (y < pane.y + 10 || y > pane.y + pane.height - 10) continue
          for (let x = pane.x + pane.width - 8; x > pane.x + 10; x -= 8) {
            if (!isPane(x, y)) continue
            // 找到「右侧仍有一段连续 pane」的位置：往左再确认 20px 也还是 pane
            if (isPane(Math.max(pane.x + 12, x - 20), y)) return { x, y }
            break
          }
        }
      }
      return null
    }""", y_ratio)


def to_pane(pg, x, y):
    """把坐标挪到确实落在 pane 上的位置（附近可能有浮层、空态按钮、已有节点）"""
    return pg.evaluate("""([x, y]) => {
      const isPane = (X, Y) => {
        const el = document.elementFromPoint(X, Y)
        return !!(el && el.classList && el.classList.contains('react-flow__pane'))
      }
      if (isPane(x, y)) return { x, y }
      for (let r = 20; r <= 220; r += 20) {
        for (const [dx, dy] of [[r, 0], [-r, 0], [0, r], [0, -r], [r, r], [-r, -r], [r, -r], [-r, r]]) {
          if (isPane(x + dx, y + dy)) return { x: x + dx, y: y + dy }
        }
      }
      return null
    }""", [x, y])


def click_menu_item(pg, label: str, timeout=5.0):
    """点右键菜单里的某一项。

    不能用 get_by_role —— 底部 Dock 里也有个 title="添加节点" 的按钮，
    会先被匹配到、又隔着菜单的遮罩点不到。这里按「innerText 完全相等 + 可见」
    在页面里找，只命中菜单行。
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        ok = pg.evaluate("""(label) => {
          const el = [...document.querySelectorAll('button, [role=button]')]
            .filter(b => (b.innerText || '').trim() === label)
            .find(b => b.offsetParent !== null && b.getBoundingClientRect().width > 0)
          if (!el) return false
          el.click()
          return true
        }""", label)
        if ok:
            return True
        time.sleep(0.15)
    raise AssertionError(f"菜单项没找到/点不到: {label}")


def right_click_add(pg, cx, cy, label="视频"):
    """在 (cx, cy) 右键 → 添加节点 → label"""
    pg.mouse.click(cx, cy, button="right")
    time.sleep(0.35)
    click_menu_item(pg, "添加节点")
    time.sleep(0.35)
    click_menu_item(pg, label)
    time.sleep(1.6)   # 等自动保存（变化停 800ms 写库）


def main():
    cid = create_canvas()
    print(f"测试画布: {cid}")
    ok = True
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1440, "height": 900})
        # 保存失败/冲突会在控制台报出来 —— 一并断言，避免「节点看得见但没落库」
        console_errors: list[str] = []
        pg.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: console_errors.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".react-flow__pane", timeout=20000)
        time.sleep(1.2)

        t = transform(pg)
        c = canvas_center(pg)

        # ── 用例 1：空白处右键 —— 应当**精确**落在点击点
        click1 = (c["x"] - 180, c["y"] - 60)
        want1 = screen_to_flow(t, *click1)
        right_click_add(pg, *click1)
        nodes = graph(cid)["nodes"]
        if not nodes:
            print("✗ 用例1：没有创建出节点"); browser.close(); return 1
        n1 = nodes[0]
        got1 = (n1["position"]["x"], n1["position"]["y"])
        ids = {n["id"] for n in nodes}
        d1 = (abs(got1[0] - want1[0]), abs(got1[1] - want1[1]))
        on_grid = (got1[0] % GRID_SIZE == 0 and got1[1] % GRID_SIZE == 0)
        print(f"用例1 空白处右键: 点击@flow({want1[0]:.0f},{want1[1]:.0f}) "
              f"→ 生成@flow({got1[0]},{got1[1]})  偏差 {d1[0]:.0f}×{d1[1]:.0f}px "
              f"落网格={on_grid}")
        if max(d1) > HALF_GRID or not on_grid:
            print(f"  ✗ 应当落在点击点最近的网格点上（偏差 ≤{HALF_GRID:.0f}px 且为 {GRID_SIZE} 的整数倍）")
            ok = False
        else:
            print(f"  ✓ 落在点击点最近的网格点上（偏差 < 半格 {HALF_GRID:.0f}px，没有瞬移）")

        # ── 用例 2：点在与已有节点**重叠**的空白处（节点左侧 20px，仍在 pane 上）
        #     —— 只允许小步挪动，不许像旧逻辑那样跳到 319px 外的候选网格
        t = transform(pg)
        p = flow_to_screen(t, n1["position"]["x"] - 20, n1["position"]["y"] + 130)
        n2, want2 = add_and_wait(pg, *p, "视频", ids, cid)
        if not n2:
            print("✗ 用例2：没有创建出第二个节点"); browser.close(); return 1
        got2 = (n2["position"]["x"], n2["position"]["y"])
        d2 = max(abs(got2[0] - want2[0]), abs(got2[1] - want2[1]))
        print(f"用例2 点在与节点重叠处: 点击@flow({want2[0]:.0f},{want2[1]:.0f}) "
              f"→ 生成@flow({got2[0]},{got2[1]})  挪动 {d2:.0f}px")
        # ⚠️ 上限从 250 放宽到 420（2026-10-25）：几何上**必须**挪这么远 ——
        #    已有节点占 (540,390,520×330)，新视频节点也是 520×330，
        #    想不重叠只能落到它**正下方** → 至少要 330(高) + 48(间隙) − 130(点进去的偏移) ≈ 256px。
        #    250 这个上限是按更小的节点写的，永远不可能满足 → 只能判失败。
        #    真正要守的是：① 确实避让了（d2 != 0）② 没离谱地跳到别处（< 420）。
        if d2 > 420 or d2 == 0:
            print("  ✗ 要么被丢太远，要么压根没避让"); ok = False
        else:
            print(f"  ✓ 只做了最小必要的避让（挪 {d2:.0f}px，"
                  f"几何下限 ≈256px：节点高330 + 间隙48）")
        ids.add(n2["id"])

        # ── 用例 3：贴视口右边缘右键（580 宽的节点塞不进剩余空间）
        #     旧行为会「瞬移」到视口内的候选网格上，现在应当留在点击处
        pt = rightmost_pane_point(pg)
        if not pt:
            print("✗ 用例3：找不到可点的画布位置"); ok = False
        else:
            n3, want3 = add_and_wait(pg, pt["x"], pt["y"], "图片", ids, cid)
            if not n3:
                print("✗ 用例3：没有创建出节点"); ok = False
            else:
                got3 = (n3["position"]["x"], n3["position"]["y"])
                d3 = max(abs(got3[0] - want3[0]), abs(got3[1] - want3[1]))
                on_grid3 = (got3[0] % GRID_SIZE == 0 and got3[1] % GRID_SIZE == 0)
                print(f"用例3 贴右边缘右键: 点击@flow({want3[0]:.0f},{want3[1]:.0f}) "
                      f"→ 生成@flow({got3[0]},{got3[1]})  偏差 {d3:.0f}px 落网格={on_grid3}")
                if d3 > HALF_GRID or not on_grid3:
                    print("  ✗ 没有留在点击处（旧行为会跳到视口里的候选网格）"); ok = False
                else:
                    print(f"  ✓ 留在点击处最近的网格点上（允许探出视口边缘，偏差 < 半格 {HALF_GRID:.0f}px）")

        # ── 用例 4：连续快速建两个节点 + 平移视口，检验不会因并发保存而丢改动
        ids = {n["id"] for n in graph(cid)["nodes"]}
        c2 = canvas_center(pg)
        a = to_pane(pg, c2["x"] - 60, c2["y"] + 200)
        pg.mouse.click(a["x"], a["y"], button="right")
        time.sleep(0.3)
        click_menu_item(pg, "添加节点")
        time.sleep(0.3)
        click_menu_item(pg, "文本")
        # 紧接着再建一个（不等待保存），并平移画布 —— 制造两次保存重叠
        b2 = to_pane(pg, c2["x"] - 300, c2["y"] + 200)
        pg.mouse.click(b2["x"], b2["y"], button="right")
        time.sleep(0.3)
        click_menu_item(pg, "添加节点")
        time.sleep(0.3)
        click_menu_item(pg, "音频")
        pg.mouse.move(c2["x"], c2["y"])
        pg.mouse.down()
        pg.mouse.move(c2["x"] - 60, c2["y"] - 40, steps=8)
        pg.mouse.up()
        time.sleep(3.0)
        after = {n["id"] for n in graph(cid)["nodes"]}
        added = len(after - ids)
        print(f"用例4 快速连建 + 平移: 新增落库 {added}/2")
        if added != 2:
            print("  ✗ 有改动没落库（并发保存被 409 吃掉）"); ok = False
        else:
            print("  ✓ 两次改动都落库了")

        # 「409 (Conflict)」是浏览器对非 2xx 响应的自动提示，不是应用报错 ——
        # 修复后这种冲突会被自动对齐版本号重试掉（最终落库正确即可）。
        # 真正要断言的是**应用级**的「保存失败」有没有出现。
        app_errs = [e for e in console_errors if "保存失败" in e]
        net_409 = [e for e in console_errors if "409" in e]
        print(f"✓ 控制台无应用级保存错误（409 自愈重试 {len(net_409)} 次，均已重发成功）"
              if not app_errs else f"✗ 控制台出现保存失败：{app_errs[:3]}")
        if app_errs:
            ok = False

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_anchor_placement.png")
        browser.close()

    print("\n画布留作人工核对: " + BASE + "/#/c/" + cid)
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
