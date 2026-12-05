# -*- coding: utf-8 -*-
"""验证端口「＋」：灰白样式、完整落在节点外、仍可拖线。"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_gray", "ratio": "16:9"}).json()
cid = cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [
        {"id": "a", "type": "text", "position": {"x": -120, "y": -60},
         "data": {"title": "节点A", "content": "内容A", "meta": {"touched": True},
                  "width": 300, "height": 210}},
        {"id": "b", "type": "text", "position": {"x": 430, "y": 190},
         "data": {"title": "节点B", "content": "内容B", "meta": {"touched": True},
                  "width": 300, "height": 210}},
    ],
    "edges": [], "viewport": {"x": 560, "y": 420, "zoom": 0.9}, "baseRevision": 0}).raise_for_status()

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=3)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.0)

        style = pg.evaluate("""()=>{const h=document.querySelector('.port-plus-handle');
          const b=h.getBoundingClientRect(); const s=getComputedStyle(h);
          return {size:[Math.round(b.width),Math.round(b.height)],
                  border:s.borderTopColor, bg:s.backgroundColor,
                  total:document.querySelectorAll('.port-plus-handle').length};}""")
        print("样式:", style)
        has_blue = "c-accent" in style["border"] or (style["border"].startswith("rgb(")
                    and style["border"] not in ("rgb(255, 255, 255)",))
        print("  →", "✓ 灰白无蓝" if style["border"] == "rgb(255, 255, 255)"
              else f"当前描边 {style['border']}")

        geo = pg.evaluate("""()=>{
          const h=document.querySelector('.react-flow__node[data-id="a"] .port-plus-handle')
                    .getBoundingClientRect();
          const card=document.querySelector('.react-flow__node[data-id="a"] .canvas-node')
                    .getBoundingClientRect();
          return {h:[Math.round(h.x),Math.round(h.right),Math.round(h.y)],
                  card:[Math.round(card.left),Math.round(card.right)]};}""")
        print("圆 x:", geo["h"][0], "..", geo["h"][1], "| 卡片:", geo["card"])
        outside = geo["h"][1] <= geo["card"][0]
        print("  → 圆完整在节点外:", "✓" if outside else f"✗ 压进 {geo['card'][0]-geo['h'][1]}px")

        hcx = (geo["h"][0] + geo["h"][1]) // 2
        hcy = geo["h"][2]
        clip = {"x": max(0, geo["h"][0] - 30), "y": max(0, hcy - 60), "width": 150, "height": 130}
        pg.mouse.move(700, 820); time.sleep(0.5)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_gray_normal.png", clip=clip)
        pg.mouse.move(hcx, hcy); time.sleep(0.6)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_gray_hover.png", clip=clip)

        # 仍可拖线
        tb = pg.evaluate("""()=>{const e=document.querySelector(
            '.react-flow__node[data-id="b"] .port-plus-handle');
          const b=e.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")
        pg.mouse.move(hcx, hcy); time.sleep(0.3)
        pg.mouse.down(); time.sleep(0.3)
        for i in range(1, 9):
            pg.mouse.move(hcx + (tb[0]-hcx)*i/8, hcy + (tb[1]-hcy)*i/8, steps=2)
            time.sleep(0.13)
        pg.mouse.up(); time.sleep(2.0)
        g = c.get(f"{BASE}/api/canvases/{cid}/graph").json()
        ok = len(g["edges"]) > 0
        print("拖线:", [(e["source"], "→", e["target"]) for e in g["edges"]],
              "→", "✓ 仍可连线" if ok else "✗ 连不上")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
    print("已清理")
