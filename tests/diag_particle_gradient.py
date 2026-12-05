# -*- coding: utf-8 -*-
"""验证粒子渐变：每颗粒子拆成 4 段，opacity 递减 1 / .78 / .57 / .35。"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_chk", "ratio": "16:9"}).json()
cid = cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [
        {"id": "a", "type": "text", "position": {"x": -620, "y": -120},
         "data": {"title": "A", "content": "A", "meta": {"touched": True},
                  "width": 300, "height": 210}},
        {"id": "b", "type": "text", "position": {"x": 340, "y": 60},
         "data": {"title": "B", "content": "B", "meta": {"touched": True},
                  "width": 300, "height": 210}},
    ],
    "edges": [], "viewport": {"x": 700, "y": 450, "zoom": 0.62}, "baseRevision": 0}).raise_for_status()

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.0)

        hA = pg.evaluate("""()=>{const h=document.querySelector(
            '.react-flow__node[data-id="a"] .react-flow__handle-right');
          const b=h.getBoundingClientRect(); return [b.x+b.width/2,b.y+b.height/2];}""")
        tb = pg.evaluate("""()=>{const h=document.querySelector(
            '.react-flow__node[data-id="b"] .react-flow__handle-left');
          const b=h.getBoundingClientRect(); return [b.x+b.width/2,b.y+b.height/2];}""")

        pg.mouse.move(hA[0], hA[1]); time.sleep(0.4)
        pg.mouse.down(); time.sleep(0.3)
        for i in range(1, 9):
            pg.mouse.move(hA[0]+(tb[0]-hA[0])*i/8, hA[1]+(tb[1]-hA[1])*i/8, steps=2)
            time.sleep(0.09)
        pg.mouse.up(); time.sleep(1.2)

        rows = pg.evaluate("""()=>{
          const e=document.querySelector('.react-flow__edge');
          const ps=[...e.querySelectorAll('.cv-flow path')];
          return ps.map(p=>({
            op:+(+getComputedStyle(p).opacity).toFixed(2),
            da:p.getAttribute('stroke-dasharray'),
            off:Math.round(parseFloat(p.getAttribute('stroke-dashoffset')))}));}""")

        print(f"粒子段总数: {len(rows)}（3 颗粒子 × 4 段）")
        for i, x in enumerate(rows):
            print(f"  seg{i:2d}  opacity={x['op']:.2f}  dash={x['da']:>12}  offset={x['off']}")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
    print("已清理")
