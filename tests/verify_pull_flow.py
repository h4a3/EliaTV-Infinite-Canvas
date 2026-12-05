# -*- coding: utf-8 -*-
"""验证「拉线松手」修复：
  ① 松手后待定虚线仍在（原来这里线会消失）
  ② 点「＋」展开菜单
  ③ 选「图片生成」→ 新节点 + 真实连线都建出来
"""
import time, httpx
from playwright.sync_api import sync_playwright
from PIL import Image

BASE = "http://127.0.0.1:8100"
OUT = "E:/EliaTV-Infinite-Canvas/tests/_flow"
c = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = c.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

cv = http("POST", "/api/canvases", {"name": "_tmp_flow2", "ratio": "16:9"})
cid = cv["id"]
http("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": [{"id": "a", "type": "text", "position": {"x": -260, "y": -80},
               "data": {"title": "源节点", "content": "源", "meta": {"touched": True},
                        "width": 300, "height": 210}}],
    "edges": [], "viewport": {"x": 560, "y": 420, "zoom": 0.85}, "baseRevision": 0})

def db():
    g = http("GET", f"/api/canvases/{cid}/graph")
    return len(g["nodes"]), len(g["edges"]), g

def dom(pg):
    return pg.evaluate("""()=>({nodes:document.querySelectorAll('.react-flow__node').length,
      edges:document.querySelectorAll('.react-flow__edge').length,
      conn:document.querySelectorAll('.react-flow__connectionline').length,
      pendingDash:document.querySelectorAll('svg path[stroke-dasharray]').length})""")

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)
        print("起始: DB 节点/边 =", db()[:2], "| DOM", dom(pg))

        h = pg.evaluate("""()=>{const e=document.querySelector(
            '.react-flow__node[data-id="a"] .react-flow__handle-right');
          const b=e.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")

        pg.mouse.move(h[0], h[1]); time.sleep(0.4)
        pg.mouse.down(); time.sleep(0.3)
        for i in range(1, 9):
            pg.mouse.move(h[0] + 320*i/8, h[1] + 150*i/8, steps=3); time.sleep(0.14)
        pg.mouse.up(); time.sleep(1.6)

        r = dom(pg)
        print("① 松手后: DOM", r, "| DB 节点/边 =", db()[:2])
        print("   →", "✓ 待定虚线在（线没丢）" if r["pendingDash"] >= 1 else "✗ 线丢了")
        pg.screenshot(path=f"{OUT}_released.png")

        # 像素验证：源锚点到松手点之间应有线的颜色
        seg = pg.evaluate("""()=>{const p=document.querySelector('svg path[stroke-dasharray]');
          if(!p) return null; const L=p.getTotalLength(); const pt=p.getPointAtLength(L/2);
          const m=p.getScreenCTM(); return {x:Math.round(m.a*pt.x+m.c*pt.y+m.e),
                                            y:Math.round(m.b*pt.x+m.d*pt.y+m.f)};}""")
        if seg:
            im = Image.open(f"{OUT}_released.png").convert("RGB")
            px = [im.getpixel((seg['x']+d, seg['y'])) for d in range(-4, 5)]
            print("   线中点像素:", px, "（有蓝色=线真的画出来了）")

        # ② 点「＋」
        pg.evaluate("""()=>{const b=[...document.querySelectorAll('button')]
          .find(x=>x.title==='展开下游动作'); b&&b.click();}""")
        time.sleep(1.2)
        menu = pg.evaluate("""()=>{const t=[...document.querySelectorAll('button')]
          .map(b=>b.innerText.trim()).filter(x=>/生成|配音|脚本/.test(x));
          return t;}""")
        print("② 菜单项:", menu)
        pg.screenshot(path=f"{OUT}_menu.png")

        # ③ 选「图片生成」
        ok = pg.evaluate("""()=>{const b=[...document.querySelectorAll('button')]
          .find(x=>(x.innerText||'').includes('图片生成')); if(!b) return false;
          b.click(); return true;}""")
        print("③ 点图片生成:", ok)
        time.sleep(2.5)
        n, e, g = db()
        r2 = dom(pg)
        print("   结果: DB 节点/边 =", (n, e), "| DOM", r2)
        for ed in g["edges"]:
            print("     边:", ed["source"], "→", ed["target"])
        print("   →", "✓ 节点和连线都建出来了" if (n == 2 and e == 1) else "✗ 不符合预期")
        print("   →", "✓ 待定虚线已清除" if r2["pendingDash"] == 0 else "✗ 虚线还在")
        pg.screenshot(path=f"{OUT}_created.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{cid}")
    print("临时画布已删除")
