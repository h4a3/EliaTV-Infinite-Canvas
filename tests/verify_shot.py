# -*- coding: utf-8 -*-
"""在用户真实画布上，按节点 id 精确取图。
方法：直接用 element.screenshot() 截 .canvas-node（Playwright 自动滚动定位），
再单独量一遍「卡片外的元素」（功能栏/标题栏在卡片外，元素截图拍不到）。
前几版失败原因：手算 clip 坐标 + 改 .react-flow__viewport 的 transform 都被 React Flow 覆盖。
"""
import time, json, urllib.request, sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"

g = json.loads(urllib.request.urlopen(f"{BASE}/api/canvases/{CANVAS}/graph", timeout=60).read())
picks = []
for n in g.get("nodes", []):
    nid = n["id"]
    if nid.startswith("ghost_"):
        continue
    dd = n.get("data") or {}
    if not (dd.get("fileId") or (dd.get("content") or "").strip()):
        continue
    picks.append((nid, n.get("type")))

only = sys.argv[1].split(",") if len(sys.argv) > 1 else None
if only:
    picks = [(n, t) for n, t in picks if n in only]

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)

    for nid, typ in picks:
        node = pg.query_selector(f'.react-flow__node[data-id="{nid}"]')
        card = pg.query_selector(f'.react-flow__node[data-id="{nid}"] .canvas-node')
        if not node or not card:
            print(f"{nid}: 缺失"); continue
        node.scroll_into_view_if_needed()
        time.sleep(0.5)

        # 选中（功能栏/输入框只在选中时出现）
        bb = card.bounding_box()
        pg.mouse.click(bb["x"] + bb["width"] / 2, bb["y"] + min(30, bb["height"] / 2))
        time.sleep(1.3)

        card = pg.query_selector(f'.react-flow__node[data-id="{nid}"] .canvas-node')
        # ① 卡片本体
        card.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_c_{typ}_{nid}.png")
        # ② 含卡片外区域（功能栏/标题栏在卡片外，元素截图拍不到）
        card.scroll_into_view_if_needed()
        time.sleep(0.4)
        bb = card.bounding_box()
        vw, vh = pg.viewport_size["width"], pg.viewport_size["height"]
        x0 = max(0.0, bb["x"] - 50)
        y0 = max(0.0, bb["y"] - 130)
        x1 = min(float(vw), x0 + 700)
        y1 = min(float(vh), bb["y"] + bb["height"] + 60)
        if x1 - x0 > 20 and y1 - y0 > 20:
            pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_c_{typ}_{nid}_ctx.png",
                          clip={"x": x0, "y": y0,
                                "width": x1 - x0, "height": y1 - y0})
        print(f"✓ {typ:6} {nid}  卡片 {bb['width']:.0f}x{bb['height']:.0f}")
    b.close()
