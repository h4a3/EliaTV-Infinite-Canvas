# -*- coding: utf-8 -*-
"""复现「拉锚点松手连线丢失」，这次更贴近真人操作：
  · 拖动前先 hover 锚点（真人会先瞄准）
  · 分段慢速移动，每段都停一下（React Flow 需要 pointermove 累积）
  · 落到目标节点时停 1 秒再松手
同时监听页面上的连接线元素与库里的落库情况。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = c.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

cv = http("POST", "/api/canvases", {"name": "_tmp_link2", "ratio": "16:9"})
cid = cv["id"]
http("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": [
        {"id": "a", "type": "text", "position": {"x": -400, "y": 0},
         "data": {"title": "A", "content": "AAA", "meta": {"touched": True},
                  "width": 300, "height": 210}},
        {"id": "b", "type": "text", "position": {"x": 200, "y": 0},
         "data": {"title": "B", "content": "BBB", "meta": {"touched": True},
                  "width": 300, "height": 210}},
    ],
    "edges": [], "viewport": {"x": 560, "y": 420, "zoom": 0.8}, "baseRevision": 0})

def snap(pg):
    return pg.evaluate("""()=>({
      edges: document.querySelectorAll('.react-flow__edge').length,
      conn: document.querySelectorAll('.react-flow__connectionline, .react-flow__connection').length,
      connecting: !!document.querySelector('.react-flow__pane.dragging, .react-flow__handle.connectingfrom'),
      handles: [...document.querySelectorAll('.react-flow__handle')]
        .filter(h=>h.classList.contains('connectingto')||h.classList.contains('valid'))
        .length,
    })""")

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)

        h = pg.evaluate("""()=>{const e=document.querySelector(
            '.react-flow__node[data-id="a"] .react-flow__handle-right');
          const b=e.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")
        tgt = pg.evaluate("""()=>{const e=document.querySelector(
            '.react-flow__node[data-id="b"] .canvas-node');
          const b=e.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")
        print("锚点:", [round(x) for x in h], " 目标:", [round(x) for x in tgt])

        # 1) 先悬停锚点（真人会先瞄准）
        pg.mouse.move(h[0], h[1]); time.sleep(0.8)
        print("hover 锚点:", snap(pg))

        # 2) 按下并开始移动
        pg.mouse.down(); time.sleep(0.4)
        pg.mouse.move(h[0] + 12, h[1] + 6, steps=3); time.sleep(0.3)
        print("刚按下+微动:", snap(pg))

        # 3) 分段慢速移向目标
        for i in range(1, 9):
            x = h[0] + (tgt[0] - h[0]) * i / 8
            pg.mouse.move(x, h[1], steps=2)
            time.sleep(0.22)
        print("到达目标上方:", snap(pg))
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_link_dragging.png")

        # 4) 在目标上停一秒再松手
        pg.mouse.move(tgt[0], tgt[1]); time.sleep(1.2)
        print("停在目标上:", snap(pg))
        pg.mouse.up(); time.sleep(2.5)

        g = http("GET", f"/api/canvases/{cid}/graph")
        print("\n松手后: DOM", snap(pg), "| 库里连线", len(g["edges"]))
        for e in g["edges"]:
            print("   ", e["source"], "→", e["target"])
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_link_done.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{cid}")
    print("临时画布已删除")
