# -*- coding: utf-8 -*-
"""验证视频节点 composer 底部胶囊的排序（对齐 LibTV）。

用户要求：把「视频参数 / 视频生成模式 / 使用生成视频模型」三颗胶囊
按 LibTV 的顺序排好（并对照了当前的乱序）。

现在应当长这样：
    模型胶囊 │ 生成模式胶囊 · 参数胶囊        ↑发送
（模型在左、参数贴着发送键 —— 与图片节点的 composer 同一套顺序）

同时断言：
  · 那个**不可点**的「豆包 Seedance」静态胶囊已经删掉（它和模型胶囊重复）
  · 三颗胶囊都能用**真实鼠标点击**展开，展开后**同一时刻只有一个是开的**

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。
"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
VIDEO_FILE = "73bf89ec321d"     # 素材库里现成的 mp4（只读取）

ORDER = """() => {
  const foot = document.querySelector('.react-flow__node.selected .composer-foot')
  if (!foot) return { err: 'composer-foot 没渲染（节点没选中？）' }
  const items = [...foot.children].map((el) => {
    const cs = getComputedStyle(el)
    if (cs.position === 'absolute') return null          // 展开的弹层不算胶囊
    if (el.classList.contains('foot-divider')) return '|'
    const t = (el.innerText || '').trim().replace(/\\s+/g, ' ')
    return t.slice(0, 24)
  }).filter(Boolean)
  const pills = [...foot.querySelectorAll('.composer-pill')].map((b) => ({
    cls: b.className, text: (b.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 30),
    title: b.getAttribute('title'), tag: b.tagName,
  }))
  return { items, pills }
}"""

PANELS = """() => {
  /* 光看 DOM 里有没有是不够的 —— .node-composer 上有 overflow:hidden,
     面板是绝对定位向上弹的，会被整块裁掉：DOM 里有、屏幕上却什么都没有。
     所以这里必须用 elementFromPoint 证明它**真的画在了那个位置的最上层**。 */
  const info = (sel) => {
    const el = document.querySelector(sel)
    if (!el) return null
    const r = el.getBoundingClientRect()
    const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)
    return {
      w: +r.width.toFixed(0), h: +r.height.toFixed(0),
      pos: getComputedStyle(el).position,
      onTop: !!(top && (el === top || el.contains(top))),
      inViewport: r.width > 1 && r.height > 1 && r.top >= -1 && r.bottom <= innerHeight + 1,
    }
  }
  return { param: info('.vid-param'), mode: info('.vid-mode'), model: info('.vid-mlist'),
           caps: [...document.querySelectorAll('.react-flow__node.selected .composer-pill')]
                   .map((b) => (b.getAttribute('title') || '')) }
}"""


PANEL_SEL = {"param": ".vid-param", "mode": ".vid-mode", "model": ".vid-mlist"}


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def main():
    cid = api("POST", "/api/canvases", {"name": "视频胶囊排序（可删）"})["id"]
    # 视频节点必须**带一个视频**（fileId）：空视频节点现在默认不显示 composer
    # （见 verify_video_empty_node.py），拿不到胶囊。
    api("PUT", f"/api/canvases/{cid}/graph", {
        "nodes": [
            {"id": "v1", "type": "video", "position": {"x": 120, "y": 120},
             "data": {"title": "v1", "content": "", "fileId": VIDEO_FILE, "meta": {},
                      "width": 420, "height": 290}},
            {"id": "img1", "type": "image", "position": {"x": 760, "y": 120},
             "data": {"title": "img1", "content": "", "fileId": None, "meta": {},
                      "width": 420, "height": 290}},
        ],
        "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
    print(f"测试画布: {cid}")
    ok = True
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1600, "height": 950})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".react-flow__node[data-id='v1']", timeout=20000)
        time.sleep(1.2)

        def node_pt(nid):
            return pg.evaluate("""(id) => { const r =
              document.querySelector(`.react-flow__node[data-id="${id}"]`).getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height * 0.3 } }""", nid)

        def select(nid):
            if pg.evaluate("""(id) => !!document.querySelector(
                 `.react-flow__node[data-id="${id}"].selected`)""", nid):
                return
            pg.keyboard.press("Escape")
            time.sleep(0.2)
            b = node_pt(nid)
            pg.mouse.click(b["x"], b["y"])
            time.sleep(0.7)

        def ensure_v1_composer():
            """有视频的节点默认**不**显示输入框（只显示功能条），
            要点视频右上角的魔杖（openGen）才把输入框叫出来。"""
            if pg.evaluate("""() => !!document.querySelector(
                 '.react-flow__node.selected .node-composer')"""):
                return
            w = pg.evaluate("""() => { const b = document.querySelector(
                '.react-flow__node[data-id="v1"] .node-media button')
              if (!b) return null
              const r = b.getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }""")
            assert w, "找不到视频右上角的魔杖按钮"
            pg.mouse.click(w["x"], w["y"])
            time.sleep(0.8)

        def click_cap(title):
            pt = pg.evaluate("""(t) => {
              const b = [...document.querySelectorAll(
                '.react-flow__node.selected .composer-pill')]
                .find((x) => (x.getAttribute('title') || '').includes(t))
              if (!b) return null
              const r = b.getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
            }""", title)
            if not pt:
                raise AssertionError(f"找不到胶囊: {title}")
            pg.mouse.click(pt["x"], pt["y"])
            time.sleep(0.5)

        def zoom_now():
            return pg.evaluate("""() => new DOMMatrixReadOnly(getComputedStyle(
              document.querySelector('.react-flow__viewport')).transform).a""")

        def panel_w(sel):
            return pg.evaluate("""(s) => { const e = document.querySelector(s)
              return e ? +e.getBoundingClientRect().width.toFixed(1) : null }""", sel)

        # 滚轮缩放：必须让指针落在**真正的 pane** 上。
        # （右上角那片点阵是 .react-flow__background 的 SVG，在它上面滚轮不会缩放，
        #   直接写死坐标就会「zoom 1.000→1.000」——踩过一次。）
        def pane_point():
            return pg.evaluate("""() => {
              const pane = document.querySelector('.react-flow__pane')
              const r = pane.getBoundingClientRect()
              for (let y = r.bottom - 30; y > r.top + 40; y -= 16) {
                for (let x = r.right - 30; x > r.left + 40; x -= 16) {
                  if (document.elementFromPoint(x, y) === pane) return { x, y }
                }
              }
              return null
            }""")

        def wheel_zoom(dy):
            pt = pane_point()
            assert pt, "找不到落在 pane 上的滚轮位置"
            pg.mouse.move(pt["x"], pt["y"])
            pg.mouse.wheel(0, dy)
            time.sleep(0.8)

        select("v1")
        ensure_v1_composer()

        # ── 用例 1：胶囊顺序 + 没有重复的静态模型胶囊 ───────────────────
        r = pg.evaluate(ORDER)
        if r.get("err"):
            print(f"✗ {r['err']}")
            ok = False
        else:
            items = r["items"]
            print(f"用例1 底部顺序: {items}")

            def norm(s):
                return s or ""

            model_first = "Seedance" in norm(items[0])
            mode_mid = "视频" in norm(items[3]) or "文生" in norm(items[3]) or "图生" in norm(items[3])
            param_last = "·" in norm(items[4])
            ref_pick_ok = "全能参考" in norm(items[1])
            print(f"      位置0=模型({'✓' if model_first else '✗'}) "
                  f"位置1=全能参考({'✓' if ref_pick_ok else '✗'}) "
                  f"位置2=分隔线({'✓' if items[2] == '|' else '✗'}) "
                  f"位置3=生成模式({'✓' if mode_mid else '✗'}) "
                  f"位置4=参数({'✓' if param_last else '✗'})")
            dead = [x for x in r["pills"] if x["tag"] != "BUTTON"]
            print(f"      胶囊全部是 button（无死标签）: "
                  f"{'✓' if not dead else '✗ 还有 ' + str(dead)}")
            nested = pg.evaluate("""() => document.querySelectorAll(
              '.react-flow__node.selected .composer-foot > span.composer-pill').length""")
            print(f"      残留的 span.composer-pill（旧的静态胶囊）: {nested} "
                  f"{'✓' if nested == 0 else '✗ 没删干净'}")
            if not (model_first and ref_pick_ok and mode_mid and param_last
                    and items[2] == "|" and not dead and nested == 0):
                ok = False

        # ── 用例 2：三颗胶囊都能真实点开、真的画出来、且互斥 ───────────
        for title, key, label in [("选择视频模型", "model", "模型"),
                                  ("视频生成模式", "mode", "生成模式"),
                                  ("视频参数", "param", "参数")]:
            select("v1")
            ensure_v1_composer()
            click_cap(title)
            st = pg.evaluate(PANELS)
            mine = st[key]
            others = {k: st[k] for k in ("param", "mode", "model") if k != key and st[k]}
            good = bool(mine and mine["onTop"] and mine["inViewport"]) and not others
            if not mine:
                desc = "没渲染"
            else:
                desc = (f"{mine['w']}x{mine['h']} {mine['pos']} "
                        f"可见={mine['onTop']}/{mine['inViewport']}")
            print(f"用例2 点开「{label}」: {desc} 其他弹层={others if others else '无'} "
                  f"{'✓ 真的画出来了且互斥' if good else '✗'}")
            if not good:
                ok = False
            # 弹层必须**跟着自己那颗胶囊**展开（左边缘对齐），
            # 不是跟着 composer 的左边缘 —— 否则「点最右的胶囊、面板从最左冒出来」。
            anchor = pg.evaluate("""([t, s]) => {
              const cap = [...document.querySelectorAll(
                '.react-flow__node.selected .composer-pill')]
                .find((x) => (x.getAttribute('title') || '').includes(t))
              const pn = document.querySelector(s)
              if (!cap || !pn) return null
              const c = cap.getBoundingClientRect(), p = pn.getBoundingClientRect()
              return { dx: +(p.x - c.x).toFixed(1), capX: +c.x.toFixed(1), pnX: +p.x.toFixed(1) }
            }""", [title, PANEL_SEL[key]])
            if anchor is None:
                print(f"      锚点：✗ 量不到")
                ok = False
            else:
                aligned = abs(anchor["dx"]) <= 2
                print(f"      锚点：弹层左沿 - 胶囊左沿 = {anchor['dx']}px "
                      f"(胶囊 {anchor['capX']} / 弹层 {anchor['pnX']}) "
                      f"{'✓ 跟着自己那颗胶囊' if aligned else '✗ 偏了'}")
                if not aligned:
                    ok = False

        # ── 用例 3：弹层要跟画布缩放**一起**缩放（与图片节点同一行为）────
        #  用户报的正是这个：同样缩放下，视频节点的弹层跟图片节点的对不上。
        #  根因是视频弹层当时被做成了 fixed（脱离画布缩放），图片节点是 absolute（跟缩放）。
        #  判据：屏幕宽 / 画布 zoom = 「固有宽」，缩放前后应当基本不变。
        results = {}
        for nid, cap_title, sel, label in [
            ("v1", "视频参数", ".vid-param", "视频节点"),
            ("img1", "画面参数", ".param-panel", "图片节点"),
        ]:
            pg.keyboard.press("Escape")   # 先关掉上一个弹层（顺带取消选中）
            time.sleep(0.25)
            select(nid)
            ensure_v1_composer()          # 视频节点要靠魔杖才叫出输入框
            click_cap(cap_title)          # 此时必然是「打开」而不是「关闭」
            z1 = zoom_now()
            w1 = panel_w(sel)
            if w1 is None:
                print(f"用例3 {label}: ✗ 弹层没渲染（{sel}）")
                ok = False
                continue
            wheel_zoom(220)               # 缩小画布
            z2 = zoom_now()
            w2 = panel_w(sel)
            wheel_zoom(-220)              # 还原
            i1, i2 = w1 / z1, w2 / z2
            scaled = abs(z2 - z1) / z1 > 0.05           # 确实缩放了
            stable = abs(i1 - i2) <= max(1.5, i1 * 0.01)  # 固有宽不变 = 跟着缩放
            results[nid] = (z1, w1, z2, w2, i1, i2)
            print(f"用例3 {label}: zoom {z1:.3f}→{z2:.3f}，弹层屏宽 {w1:.1f}→{w2:.1f}，"
                  f"固有宽 {i1:.1f}→{i2:.1f} "
                  f"{'✓ 跟着画布一起缩放' if scaled and stable else '✗ 没跟着缩放'}")
            if not (scaled and stable):
                ok = False
            # 用 Escape 关掉，准备下一个
            pg.keyboard.press("Escape")
            time.sleep(0.3)

        # 两个节点的弹层行为要一致（都跟着缩放，不要求尺寸相同）
        if len(results) == 2:
            (_, _, _, _, vi1, vi2) = results["v1"]
            (_, _, _, _, ii1, ii2) = results["img1"]
            both_stable = abs(vi1 - vi2) <= max(1.5, vi1 * 0.01) and \
                abs(ii1 - ii2) <= max(1.5, ii1 * 0.01)
            print(f"      视频 vs 图片：固有宽视频 {vi1:.1f} / 图片 {ii1:.1f}，"
                  f"两者都跟缩放={'✓' if both_stable else '✗'}")
            if not both_stable:
                ok = False

        # 截图（让参数面板展开着，方便比对）
        select("v1")
        ensure_v1_composer()
        click_cap("视频参数")
        time.sleep(0.3)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_video_composer_order.png")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_video_composer_order.png")

        app_errs = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app_errs else f"✗ 控制台报错: {app_errs[:3]}")
        if app_errs:
            ok = False
        browser.close()
    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
