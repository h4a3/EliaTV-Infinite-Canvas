# -*- coding: utf-8 -*-
"""验证视频节点：① 空节点默认按 16:9 显示；② 时长滑杆 4-30 秒。

用户反馈（2026-10-17）：
  ·「视频节点原始比例 16:9，当前显示效果存在异常」（截图里是一张扁卡）
  ·「视频参数时长调整成 4-30 秒」

断言：
  1. 新建的空视频节点，卡片宽高比 = 16:9（1.779，容差 3%）；
  2. 数据里确实写进了 width/height（不是靠内容撑出来的巧合）；
  3. 参数面板里时长滑杆 min=4 / max=30；
  4. 把时长设成 15 → 参数胶囊显示「15s」（不再被悄悄拉回 10）。
"""
import json
import sys
import time
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
ok = True


def check(name, cond, extra=""):
    global ok
    print(f"  {'✓' if cond else '✗'} {name}{(' — ' + str(extra)) if extra else ''}")
    if not cond:
        ok = False


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def click_menu_item(pg, label, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        done = pg.evaluate("""(label) => {
          const el = [...document.querySelectorAll('button, [role=button]')]
            .filter(b => (b.innerText || '').trim() === label)
            .find(b => b.offsetParent !== null && b.getBoundingClientRect().width > 0)
          if (!el) return false
          el.click(); return true
        }""", label)
        if done:
            return True
        time.sleep(0.15)
    raise AssertionError(f"菜单项没找到: {label}")


def main():
    cid = api("POST", "/api/canvases", {"name": "__shape_check__"})["id"]
    print(f"临时画布 {cid}")
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__pane", timeout=20000)
            pg.wait_for_timeout(1200)

            c = pg.evaluate("""() => {
              const r = document.querySelector('.react-flow').getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
            }""")
            # 右键 → 添加节点 → 视频
            # ⚠️ 位置要留在视口**上半部**：卡片 326 高、composer 还挂在下方 ~120px，
            # 建在中心以下的话参数胶囊会掉到视口外（点不到 = 测不出来）。
            pg.mouse.click(c["x"] - 150, c["y"] - 260, button="right")
            pg.wait_for_timeout(400)
            click_menu_item(pg, "添加节点")
            pg.wait_for_timeout(400)
            click_menu_item(pg, "视频")
            pg.wait_for_timeout(1800)

            nodes = api("GET", f"/api/canvases/{cid}/graph").get("nodes") or []
            vnodes = [n for n in nodes if n.get("type") == "video"]
            check("新建出了视频节点", bool(vnodes), f"{len(vnodes)} 个")
            if not vnodes:
                b.close(); return
            n = vnodes[0]
            d = n.get("data") or {}
            check("data 里带 width/height", bool(d.get("width") and d.get("height")),
                  f"w={d.get('width')} h={d.get('height')}")
            ratio_val = (d.get("width") or 0) / (d.get("height") or 1)
            check("数据层比例 = 16:9", abs(ratio_val - 16 / 9) < 0.03,
                  f"w/h={ratio_val:.3f}（16:9=1.779）")

            # 卡片在页面上的实际渲染尺寸（含 zoom 不影响比例）
            rect = pg.evaluate("""() => {
              const el = document.querySelector('.react-flow__node .canvas-node');
              if (!el) return null;
              const r = el.getBoundingClientRect();
              return { w: r.width, h: r.height };
            }""")
            check("页面上量到卡片", bool(rect), rect)
            if rect:
                shown = rect["w"] / rect["h"]
                check("渲染比例 = 16:9", abs(shown - 16 / 9) < 0.05,
                      f"w/h={shown:.3f}（{rect['w']:.0f}×{rect['h']:.0f}）")

            # ── 参数面板：时长 4-30 ────────────────────────────────
            print("\n=== 参数面板 / 时长范围 ===")
            # 点卡片选中（真实鼠标）
            box = pg.evaluate("""() => {
              const el = document.querySelector('.react-flow__node .canvas-node');
              const r = el.getBoundingClientRect();
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
            }""")
            pg.mouse.click(box["x"], box["y"])
            pg.wait_for_timeout(700)
            pill = pg.query_selector(".composer-pill.vid-sum")
            check("参数胶囊出现", bool(pill))
            if pill:
                pb = pill.bounding_box()
                in_view = (pb["x"] >= 0 and pb["y"] >= 0
                           and pb["x"] + pb["width"] <= 1440
                           and pb["y"] + pb["height"] <= 900)
                check("胶囊在视口内（可安全点击）", in_view, pb)
                if in_view:
                    pg.mouse.click(pb["x"] + pb["width"] / 2, pb["y"] + pb["height"] / 2)
                    pg.wait_for_timeout(600)
                    rng = pg.evaluate("""() => {
                      const el = document.querySelector('.vp-range');
                      return el ? { min: el.min, max: el.max, value: el.value } : null;
                    }""")
                    check("时长滑杆存在", bool(rng), rng)
                    if rng:
                        check("滑杆下限 = 4", str(rng["min"]) == "4", rng["min"])
                        check("滑杆上限 = 30", str(rng["max"]) == "30", rng["max"])
                        # 设成 15（React 受控组件要用原生 setter 才认）
                        pg.evaluate("""() => {
                          const el = document.querySelector('.vp-range');
                          const set = Object.getOwnPropertyDescriptor(
                            HTMLInputElement.prototype, 'value').set;
                          set.call(el, '15');
                          el.dispatchEvent(new Event('input', { bubbles: true }));
                        }""")
                        pg.wait_for_timeout(500)
                        txt = pg.evaluate("""() => {
                          const el = document.querySelector('.composer-pill.vid-sum');
                          return el ? el.innerText.trim() : '';
                        }""")
                        check("胶囊显示 15s（没有被拉回 10）", "15s" in txt, txt)

            # ── 用例 2：库里的老节点没有 width/height（用户截图那种）──
            print("\n=== 老节点（data 无尺寸）也应显示成 16:9 ===")
            api("PUT", f"/api/canvases/{cid}/graph", {
                "nodes": [{
                    "id": "nold0001", "type": "video",
                    "position": {"x": 0, "y": 0},
                    "data": {"title": "视频节点"},
                }],
                "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
            })
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(1500)
            rect2 = pg.evaluate("""() => {
              const el = document.querySelector('.react-flow__node .canvas-node');
              if (!el) return null;
              const r = el.getBoundingClientRect();
              const empty = el.querySelector('.node-empty');
              const er = empty ? empty.getBoundingClientRect() : null;
              return { w: r.width, h: r.height,
                       emptyH: er ? er.height : null };
            }""")
            check("老节点渲染出来了", bool(rect2), rect2)
            if rect2:
                shown2 = rect2["w"] / rect2["h"]
                # 兜底是给 .node-empty 加 aspect-ratio；卡片高度 ≈ 空态高度 + 边框
                check("老节点渲染比例 ≈ 16:9（靠 aspect-ratio 兜底）",
                      abs(shown2 - 16 / 9) < 0.08,
                      f"w/h={shown2:.3f}（{rect2['w']:.0f}×{rect2['h']:.0f}）")
            b.close()
    finally:
        try:
            api("DELETE", f"/api/canvases/{cid}")
            print(f"已清理临时画布 {cid}")
        except Exception as e:  # noqa: BLE001
            print(f"清理失败（请手动删 {cid}）: {e}")

    print("\n结果：" + ("全部通过" if ok else "有失败项"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
