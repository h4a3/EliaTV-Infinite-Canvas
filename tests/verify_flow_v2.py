# -*- coding: utf-8 -*-
"""验证本轮改动：
  ① 连线颜色偏淡白
  ② 拖动圆形+加号 → 拖拽期间就出现流光（高频采样抓 dashoffset 变化）
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_c2", "ratio": "16:9"}).json()
cid = cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [
        {"id": "a", "type": "text", "position": {"x": -280, "y": -80},
         "data": {"title": "A", "content": "A", "meta": {"touched": True},
                  "width": 300, "height": 210}},
        {"id": "b", "type": "text", "position": {"x": 340, "y": 120},
         "data": {"title": "B", "content": "B", "meta": {"touched": True},
                  "width": 300, "height": 210}},
    ],
    "edges": [{"id": "e1", "source": "a", "target": "b",
               "sourceHandle": None, "targetHandle": None}],
    "viewport": {"x": 560, "y": 430, "zoom": 0.9}, "baseRevision": 0}).raise_for_status()

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.5)

        # ① 线色
        col = pg.evaluate("""()=>{const e=document.querySelector('.react-flow__edge');
          const p=[...e.querySelectorAll('path')].find(x=>{
            const w=parseFloat(getComputedStyle(x).strokeWidth);
            return w>1 && w<3;});
          const s=getComputedStyle(p);
          return {stroke:s.stroke, sw:s.strokeWidth};}""")
        print("① 连线:", col, "→", "✓ 淡白" if "233" in col["stroke"] else "✗")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_c2_line.png")

        # ② 拖动圆形+加号 → 拖拽期间是否有流光
        card = pg.evaluate("""()=>{const b=document.querySelector(
            '.react-flow__node[data-id="a"] .canvas-node').getBoundingClientRect();
          return [Math.round(b.left),Math.round(b.top),Math.round(b.right),Math.round(b.bottom)];}""")
        hA = pg.evaluate("""()=>{const h=document.querySelector(
            '.react-flow__node[data-id="a"] .react-flow__handle-right');
          const b=h.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")

        pg.mouse.move(hA[0], hA[1]); time.sleep(0.4)
        pg.mouse.down(); time.sleep(0.3)
        # 拖出去一段，然后**按住不放**高频采样
        for i in range(1, 7):
            pg.mouse.move(hA[0]+40*i/6, hA[1]+25*i/6, steps=2); time.sleep(0.1)

        seen = set()
        for _ in range(14):
            seen.add(pg.evaluate("""()=>{const ps=[...document.querySelectorAll('svg path')]
              .filter(p=>p.getAttribute('stroke-dasharray'));
              return ps.map(p=>getComputedStyle(p).strokeDashoffset).join('|');}"""))
            time.sleep(0.07)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_c2_dragging.png")
        pg.mouse.up(); time.sleep(1.2)

        print("② 拖拽中 dashoffset 状态数:", len(seen), "→",
              "✓ 流光在动" if len(seen) > 2 else "✗ 没动/没渲染")
        for s in list(seen)[:3]:
            print("    ", s[:80])
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
    print("已清理")
