# -*- coding: utf-8 -*-
"""在用户真实画布上，把每个节点**单独**移到视口正中再截图。
上一版 verify_real_canvas.py 只量数字不放大看，这次按节点逐个出图。
只读：不 PUT、不动任何数据。"""
import time, json, urllib.request, sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"

g = json.loads(urllib.request.urlopen(f"{BASE}/api/canvases/{CANVAS}/graph", timeout=60).read())
want = sys.argv[1].split(",") if len(sys.argv) > 1 else None

nodes = []
for n in g.get("nodes", []):
    nid = n["id"]
    if nid.startswith("ghost_"):
        continue
    dd = n.get("data") or {}
    # 只看「有媒体的」和「有内容的」，跳过空的引导节点
    if not (dd.get("fileId") or (dd.get("content") or "").strip()):
        continue
    nodes.append((nid, n.get("type"),
                  bool(dd.get("fileId")), bool((dd.get("content") or "").strip())))

print("候选节点:")
for nid, typ, hasf, hasc in nodes:
    print(f"  {nid} {typ:7} file={hasf} content={hasc}")

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1400, "height": 900})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)

    for nid, typ, hasf, hasc in nodes:
        if want and nid not in want:
            continue
        # 把节点平移到视口左上角附近（直接改 transform，刷新即还原，不落库）
        ok = pg.evaluate("""(id) => {
          const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
          if (!n) return false;
          const vp = document.querySelector('.react-flow__viewport');
          if (vp) vp.style.transform = 'translate(120px, 170px)';
          return true;
        }""", nid)
        if not ok:
            print(f"{nid}: 不在 DOM"); continue
        time.sleep(1.0)
        # 点一下选中（功能栏/输入框只在选中或悬停时出现）
        pg.mouse.click(300, 250)
        time.sleep(1.2)
        pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_r_{typ}_{nid}.png",
                      clip={"x": 60, "y": 110, "width": 660, "height": 480})
        print(f"✓ {typ:7} {nid} → _r_{typ}_{nid}.png")
    b.close()
