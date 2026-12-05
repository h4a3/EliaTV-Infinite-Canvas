# -*- coding: utf-8 -*-
"""验证端口「圆形+加号」：
  ① 视觉圆在节点外侧，但**连线端点仍在节点边缘**（关键）
  ② 默认隐藏、靠近淡入
  ③ 灰白无蓝
  ④ 仍可拖线、磁性跟随鼠标
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_pf", "ratio": "16:9"}).json()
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

        # ① 默认隐藏
        pg.mouse.move(100, 800); time.sleep(0.8)
        r0 = pg.evaluate("""()=>{const d=document.querySelector('.port-plus-dot');
          const s=getComputedStyle(d);
          return {opacity:s.opacity, border:s.borderTopColor,
                  count:document.querySelectorAll('.port-plus-dot').length};}""")
        print("① 默认:", r0, "→", "✓ 隐藏" if r0["opacity"] == "0" else "✗ 可见")

        card = pg.evaluate("""()=>{const b=document.querySelector(
            '.react-flow__node[data-id="a"] .canvas-node').getBoundingClientRect();
          return [Math.round(b.left),Math.round(b.top),Math.round(b.right),Math.round(b.bottom)];}""")

        # ② 靠近 → 淡入
        pg.mouse.move(card[2]+20, (card[1]+card[3])//2); time.sleep(0.9)
        r1 = pg.evaluate("""()=>{
          const dot=document.querySelector('.port-plus-dot');
          const h=dot.closest('.port-plus-handle');
          const hb=h.getBoundingClientRect(); const db=dot.getBoundingClientRect();
          const card=document.querySelector('.react-flow__node[data-id="a"] .canvas-node')
                       .getBoundingClientRect();
          return {opacity:getComputedStyle(dot).opacity,
                  handleCenterX:Math.round(hb.x+hb.width/2), cardLeft:Math.round(card.left),
                  dotX:Math.round(db.x), dotRight:Math.round(db.right),
                  border:getComputedStyle(dot).borderTopColor};}""")
        print("② 靠近淡入:", r1, "→", "✓ 淡入" if r1["opacity"] == "1" else "✗")
        print("   连线锚点(Handle 中心) x =", r1["handleCenterX"], "| 节点左边缘 =", r1["cardLeft"],
              "→", "✓ 锚点在节点边缘" if abs(r1["handleCenterX"]-r1["cardLeft"]) <= 2
              else f"✗ 偏了 {r1['handleCenterX']-r1['cardLeft']}px")
        print("   视觉圆 x =", r1["dotX"], "..", r1["dotRight"],
              "→", "✓ 在节点外" if r1["dotRight"] <= r1["cardLeft"] else "✗")
        print("   描边色:", r1["border"], "→", "✓ 灰白" if r1["border"] == "rgb(255, 255, 255)"
              or "rgb(180" in r1["border"] else "?")

        clip = {"x": max(0, r1["dotX"]-40), "y": max(0, card[1]-30),
                "width": 180, "height": (card[3]-card[1])+60}
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_pf_hover.png", clip=clip)

        # ③ 拖线 + 磁性
        # ⚠️ 起点用**视觉圆**的坐标：用户点的是圆，不是 Handle 本体。
        #    圆上有 pointer-events:auto，事件会冒泡到 Handle → 应能启动拖线。
        hcx = (r1["dotX"] + r1["dotRight"]) // 2
        hcy = card[1] + (card[3]-card[1])//2
        tb = pg.evaluate("""()=>{const d=document.querySelector(
            '.react-flow__node[data-id="b"] .port-plus-dot');
          const b=d.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")
        pg.mouse.move(hcx, hcy); time.sleep(0.35)
        pg.mouse.down(); time.sleep(0.35)
        started = pg.evaluate("""()=>({conn:document.querySelectorAll(
            '.react-flow__connectionline, .react-flow__connection').length,
            cf:document.querySelectorAll('.connectingfrom').length})""")
        print("③ 按下后:", started, "→", "✓ 拖线启动" if (started["conn"] or started["cf"]) else "✗")

        # 磁性：按住后圆应朝鼠标方向偏
        pg.mouse.move(hcx+34, hcy); time.sleep(0.45)
        mag = pg.evaluate("""()=>{const h=document.querySelector('.port-plus-handle');
          const hb=h.getBoundingClientRect(); const dot=h.querySelector('.port-plus-dot');
          const db=dot.getBoundingClientRect();
          return {magnet:h.classList.contains('magnet'),
                  mx:h.style.getPropertyValue('--mx'),
                  dotCx:Math.round(db.x+db.width/2),
                  handleCx:Math.round(hb.x+hb.width/2)};}""")
        print("   磁性跟随:", mag, "→",
              "✓ 圆跟随鼠标" if mag["magnet"] and mag["dotCx"] != mag["handleCx"] else "✗ 未跟随")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_pf_magnet.png", clip=clip)

        for i in range(1, 8):
            pg.mouse.move(hcx+(tb[0]-hcx)*i/7, hcy+(tb[1]-hcy)*i/7, steps=2); time.sleep(0.14)
        pg.mouse.up(); time.sleep(2.0)
        g = c.get(f"{BASE}/api/canvases/{cid}/graph").json()
        print("④ 连线结果:", [(e["source"], "→", e["target"]) for e in g["edges"]],
              "→", "✓ 连上" if g["edges"] else "✗")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_pf_edge.png")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
    print("已清理")
