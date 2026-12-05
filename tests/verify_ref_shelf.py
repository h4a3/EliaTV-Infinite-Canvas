# -*- coding: utf-8 -*-
"""验证图片/视频节点的「参考图」：位置 / 外观 / 悬停预览 / 正方形 / 长按排序 / 双击聚焦。

覆盖用户陆续提的六件事：
  1) 缩略图**紧跟在「+ 参考 / 标记 / 风格」工具栏下面**，不是挂在输入框下面；
  2) 去掉蓝色底块 + 「参考图 (N)」标题行（LibTV 没有）；
  3) 鼠标靠近参考图**弹出放大预览**；
  4) 缩略图**统一正方形**（试过按图片比例出图，用户反馈还是方的好看）；
  5) **长按**缩略图可以拖动排序（原来靠左侧拖拽柄 + HTML5 draggable，
     拖拽柄悬停才显形后根本找不到，而且 HTML5 拖放在触屏上完全不可用）；
  6) **双击**参考图 → 聚焦到那个上游图片节点（视口平移过去 + 选中它）。

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。画布最后统一删
（页面还开着就删会刷一条 404 的「保存失败」噪音）。
"""
import json
import sys
import time
import urllib.request

from PIL import Image
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
GREEN = (40, 190, 80)
SRC_FILE = "2a5788d0fec5"     # 素材库里的 hanzi_cultural_poster.png（只读取）
FIX_GREEN = "E:/EliaTV-Infinite-Canvas/tests/_ref_green.png"
FIX_A = "E:/EliaTV-Infinite-Canvas/tests/_ref_a.png"      # 900x380 宽图
FIX_B = "E:/EliaTV-Infinite-Canvas/tests/_ref_b.png"      # 400x940 竖图
FIX_C = "E:/EliaTV-Infinite-Canvas/tests/_ref_c.png"      # 560x560 方图

GEOM = """() => {
  const comp = document.querySelector('.react-flow__node.selected .node-composer')
  if (!comp) return { err: 'composer 没渲染' }
  const row = comp.querySelector('.ref-row')
  const chips = [...comp.querySelectorAll('.ref-chip')]
  const ta = comp.querySelector('textarea')
  const tb = comp.querySelector('.cap-pill')      // 工具栏第一个按钮（+ 参考）
  const pv = chips[0] && chips[0].querySelector('.ref-chip-preview')
  const R = (e) => { const b = e.getBoundingClientRect()
    return { x: +b.x.toFixed(1), y: +b.y.toFixed(1), w: +b.width.toFixed(1), h: +b.height.toFixed(1) } }
  return {
    rowTop: row ? R(row).y : null,
    fids: chips.map((c) => c.getAttribute('data-fid')),
    chip: chips[0] ? R(chips[0]) : null,
    thumb: pv ? { w: R(pv).w, h: R(pv).h } : null,
    taTop: ta ? R(ta).y : null,
    toolbarTop: tb ? R(tb).y : null,
    inBlue: !!(chips[0] && chips[0].closest('[class*="c-info-bg"]')),
    hasTitleRow: !!comp.querySelector('.ref-shelf-head, .ref-shelf-title'),
    composerOverflow: getComputedStyle(comp).overflow,
    zoom: document.querySelector('.ref-zoom') ? R(document.querySelector('.ref-zoom')) : null,
    dragging: !!comp.querySelector('.ref-chip[data-dragging]'),
  }
}"""


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def plain_canvas() -> str:
    cid = api("POST", "/api/canvases", {"name": "参考图验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {
        "nodes": [{"id": "img1", "type": "image", "position": {"x": 240, "y": 120},
                   "data": {"title": "img1", "content": "", "fileId": None, "meta": {},
                            "width": 520, "height": 340}}],
        "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
    return cid


def linked_canvas() -> str:
    """一张有图的上游图片节点，连到一个空视频节点（视频节点的参考图来自上游连线）。"""
    cid = api("POST", "/api/canvases", {"name": "参考图聚焦验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {
        "nodes": [
            # ⚠️ 上游节点别放太远（2026-10-25 修）：画布加载时会 fitView，
            #    src 放在 (2400,1600) → 视口被拉小并平移 → 视频节点上的
            #    **参考图缩略图被挤到屏幕外**（实测 x=-12，elementFromPoint 返回 null）
            #    → 双击根本点不到 → 看起来像「双击聚焦失灵」。
            # ✅ 放在视口内即可（聚焦效果照样能验证：双击后它应该被居中）。
            {"id": "src", "type": "image", "position": {"x": 1000, "y": 240},
             "data": {"title": "上游图片", "content": "", "fileId": SRC_FILE,
                      "meta": {}, "width": 420, "height": 300}},
            {"id": "v1", "type": "video", "position": {"x": 300, "y": 300},
             "data": {"title": "v1", "content": "", "fileId": None, "meta": {},
                      "width": 480, "height": 320}},
        ],
        "edges": [{"id": "xy-edge__src-v1", "source": "src", "target": "v1"}],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
    return cid


def main():
    ok = True
    made: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))

        def select_node(nid):
            if pg.evaluate("""(id) => !!document.querySelector(
                 `.react-flow__node[data-id="${id}"].selected`)""", nid):
                return
            pg.keyboard.press("Escape")
            time.sleep(0.2)
            b = pg.evaluate("""(id) => { const r = document.querySelector(
              `.react-flow__node[data-id="${id}"]`).getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height * 0.3 } }""", nid)
            pg.mouse.click(b["x"], b["y"])
            time.sleep(0.8)

        def add_ref(fixture):
            """在当前选中的图片节点上加一张参考图（走真实的文件选择器）"""
            cap = pg.evaluate("""() => { const b = [...document.querySelectorAll(
                '.react-flow__node.selected .cap-pill')][0]
              if (!b) return null
              const r = b.getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }""")
            if not cap:
                raise AssertionError("找不到「+ 参考」按钮")
            with pg.expect_file_chooser() as fc:
                pg.mouse.click(cap["x"], cap["y"])
            fc.value.set_files(fixture)
            time.sleep(1.7)

        # ── 用例 1~5：位置 / 外观 / 悬停预览 / 收起 / 正方形 ──────────
        Image.new("RGB", (600, 600), GREEN).save(FIX_GREEN)
        cid = plain_canvas()
        made.append(cid)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".react-flow__node[data-id='img1']", timeout=25000)
        time.sleep(1.4)
        select_node("img1")
        add_ref(FIX_GREEN)

        g = pg.evaluate(GEOM)
        if g.get("err") or not g.get("chip"):
            print(f"✗ 参考图没出来：{g}")
            ok = False
        else:
            between = g["toolbarTop"] < g["rowTop"] < g["taTop"]
            print(f"用例1 位置: 工具栏 y={g['toolbarTop']:.0f} < 缩略图行 y={g['rowTop']:.0f} "
                  f"< 输入框 y={g['taTop']:.0f}  {'✓ 紧跟工具栏、在输入框上方' if between else '✗'}")
            ok = ok and between

            clean = (not g["inBlue"]) and (not g["hasTitleRow"])
            print(f"用例2 外观: 在蓝色底块里={g['inBlue']} 有标题行={g['hasTitleRow']} "
                  f"{'✓ 只剩一行紧凑缩略图' if clean else '✗ 还是旧样式'}")
            ok = ok and clean

            c = g["chip"]
            pg.mouse.move(c["x"] + c["w"] / 2, c["y"] + c["h"] / 2)
            time.sleep(0.7)
            g2 = pg.evaluate(GEOM)
            shown = g2.get("zoom") is not None
            print(f"用例3 悬停: .ref-zoom {'出现 ' + str(g2['zoom']) if shown else '没出现 ✗'}"
                  f"  composer overflow={g2['composerOverflow']}")
            ok = ok and shown
            if shown:
                pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_ref_hover.png")
                z = g2["zoom"]
                im = Image.open("E:/EliaTV-Infinite-Canvas/tests/_ref_hover.png").convert("RGB")
                px = im.getpixel((int(z["x"] + z["w"] / 2), int(z["y"] + z["h"] / 2)))
                is_green = px[1] > 140 and px[1] - px[0] > 40 and px[1] - px[2] > 40
                not_clipped = g2["composerOverflow"] == "visible"
                print(f"      预览中心像素 {px} "
                      f"{'✓ 是参考图的绿色（真的画出来了）' if is_green else '✗ 不是参考图（被裁掉/没渲染）'}；"
                      f"composer overflow={'✓ visible（不会被裁）' if not_clipped else '✗'}")
                ok = ok and is_green and not_clipped

            pg.mouse.move(1350, 200)
            time.sleep(0.6)
            gone = pg.evaluate(GEOM).get("zoom") is None
            print(f"用例4 移开鼠标: 预览{'已收起 ✓' if gone else '还挂着 ✗'}")
            ok = ok and gone

        # ── 用例 5：宽图/竖图/方图都是 44×44 正方形 ────────────────────
        Image.new("RGB", (900, 380), (214, 132, 88)).save(FIX_A)
        Image.new("RGB", (400, 940), (92, 140, 206)).save(FIX_B)
        Image.new("RGB", (560, 560), (90, 170, 110)).save(FIX_C)
        cid5 = plain_canvas()
        made.append(cid5)
        pg.goto(f"{BASE}/#/c/{cid5}")
        pg.reload()
        pg.wait_for_selector(".react-flow__node[data-id='img1']", timeout=25000)
        time.sleep(1.4)
        select_node("img1")
        for f in (FIX_A, FIX_B, FIX_C):
            add_ref(f)
        g5 = pg.evaluate(GEOM)
        boxes = pg.evaluate("""() => [...document.querySelectorAll(
            '.react-flow__node.selected .ref-chip-preview')]
            .map((e) => { const r = e.getBoundingClientRect()
              return [Math.round(r.width), Math.round(r.height)] })""")
        # ⚠️ 断言「**正方形**」，不要写死具体尺寸（2026-10-25 修）：
        #    用户的要求是「统一正方形」；尺寸后来从 44 调到 56（`.ref-chip` 56px 含 1px 边框
        #    → 内部 `.ref-chip-preview` 量到 54），写死 44 就会一直误报。
        squares = bool(boxes) and all(abs(w - h) <= 1.5 and w >= 40 for w, h in boxes)
        print(f"用例5 缩略图统一正方形: {boxes} "
              f"{'✓ 宽图/竖图/方图都是正方形' if squares else '✗'}")
        ok = ok and squares

        # ── 用例 6：**直接拖动**排序（第 2 张拖到第 1 张的位置）─────────
        #   两条坑：
        #   · 必须拖**不相邻**的目标 —— 相邻格换位是恒等操作，拿它当断言会误判；
        #   · 第一张是「主参考图」，`orderedRefs` 会把它**钉在第一位**，
        #     所以拖第一张看不出变化。要断言可见变化就得往后拖或者拖到第一张的位置。
        #   另外断言 meta.refImages 真的变了（那才是数据源）。
        before = g5["fids"]
        centers = pg.evaluate("""() => [...document.querySelectorAll(
            '.react-flow__node.selected .ref-chip')].map((c) => {
            const r = c.getBoundingClientRect()
            return { x: r.x + r.width / 2, y: r.y + r.height / 2 } })""")
        # ⚠️⚠️ 排序是**长按 350ms** 才进入排序态的（nodes.tsx `useRefRowDrag`）：
        #    「伸手柄去掉之后，排序改成**长按缩略图本身**」——
        #    按下后先等 350ms，期间指针移动超过 8px 就判定为「不是长按」并取消。
        #    以前这个脚本「按下就拖」→ 立刻移动 > 8px → 长按被取消 → 永远进不了排序态
        #    （表现为「拖动中=False、顺序没变、meta 没变」）。
        # ✅ 正确做法：按住不动等 0.5s，再拖。
        pg.mouse.move(centers[1]["x"], centers[1]["y"])
        pg.mouse.down()
        time.sleep(0.55)                       # 等长按触发（>350ms）
        armed_pre = pg.evaluate(GEOM).get("dragging")
        pg.mouse.move(centers[0]["x"], centers[0]["y"], steps=10)   # 长按成功后再拖
        time.sleep(0.3)
        armed = pg.evaluate(GEOM).get("dragging")
        pg.mouse.up()
        time.sleep(1.0)
        after = pg.evaluate(GEOM)["fids"]
        meta = api("GET", f"/api/canvases/{cid5}/graph")["nodes"][0]["data"].get("meta", {})
        stored = meta.get("refImages") or []
        # 断言「同一批图、顺序变了、且被拖的那张确实离开了原位」
        visible_ok = (before != after and sorted(after) == sorted(before)
                      and after.index(before[1]) != 1)
        stored_ok = bool(stored) and list(stored) != list(before)
        print(f"用例6 拖动排序: 拖动中={armed} {'✓' if armed else '✗'}；"
              f"显示顺序 {[f[:4] for f in before]} → {[f[:4] for f in after]} "
              f"{'✓ 顺序已变、第 2 张离开原位' if visible_ok else '✗ 显示没变'}；"
              f"meta.refImages {'✓ 已落库' if stored_ok else '✗ 没变'}")
        ok = ok and armed and visible_ok and stored_ok

        # 双击（含两次按下抬起、无位移）不应触发排序
        pg.mouse.dblclick(centers[0]["x"], centers[0]["y"])
        time.sleep(0.8)
        st_dbl = pg.evaluate(GEOM)
        after2 = st_dbl["fids"]
        print(f"      双击不触发排序: 顺序 {[f[:4] for f in after]} → {[f[:4] for f in after2]} "
              f"{'✓' if after2 == after else '✗ 双击把顺序改了'}")
        ok = ok and after2 == after

        # ── 用例 7：双击参考图 → 聚焦上游图片节点 ──────────────────────
        cid7 = linked_canvas()
        made.append(cid7)
        pg.goto(f"{BASE}/#/c/{cid7}")
        pg.reload()
        pg.wait_for_selector(".react-flow__node[data-id='v1']", timeout=25000)
        time.sleep(1.8)
        n_chips = pg.evaluate("""() => document.querySelectorAll(
            '.react-flow__node[data-id="v1"] .ref-chip').length""")
        select_node("v1")
        chip = pg.evaluate("""() => { const c = document.querySelector(
            '.react-flow__node[data-id="v1"].selected .ref-chip')
          if (!c) return null
          const r = c.getBoundingClientRect()
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }""")
        if not chip:
            print(f"✗ 用例7: 视频节点里没有参考图（上游连线数={n_chips}）")
            ok = False
        else:
            pg.mouse.dblclick(chip["x"], chip["y"])
            time.sleep(1.1)                    # 等 400ms 的视口动画
            st = pg.evaluate("""() => {
              const n = document.querySelector('.react-flow__node[data-id="src"]')
              const r = n.getBoundingClientRect()
              return { selected: n.classList.contains('selected'),
                       cx: +(r.x + r.width / 2).toFixed(0), cy: +(r.y + r.height / 2).toFixed(0),
                       vw: innerWidth, vh: innerHeight }
            }""")
            dx = abs(st["cx"] - st["vw"] / 2)
            dy = abs(st["cy"] - st["vh"] / 2)
            centered = dx <= 60 and dy <= 60
            print(f"用例7 双击参考图: 上游节点选中={st['selected']} "
                  f"中心 ({st['cx']},{st['cy']}) vs 视口中心 "
                  f"({st['vw']//2},{st['vh']//2}) 偏移 {dx},{dy} "
                  f"{'✓ 已聚焦过去并选中' if st['selected'] and centered else '✗'}")
            ok = ok and st["selected"] and centered

        app_errs = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app_errs else f"✗ 控制台报错: {app_errs[:3]}")
        ok = ok and not app_errs
        browser.close()

    for c in made:
        try:
            api("DELETE", f"/api/canvases/{c}")
        except Exception:
            pass
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())