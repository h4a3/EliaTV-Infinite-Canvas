# -*- coding: utf-8 -*-
"""测完整流程：从节点右侧拉线 → 松手（应弹「+」菜单）→ 点菜单建节点 → 应同时建出节点和连线。
逐步记录 DB 里节点数/边数的变化，定位线是在哪一步丢的。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = c.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

cv = http("POST", "/api/canvases", {"name": "_tmp_pullflow", "ratio": "16:9"})
cid = cv["id"]
http("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": [{"id": "a", "type": "text", "position": {"x": -200, "y": -60},
               "data": {"title": "源节点", "content": "源", "meta": {"touched": True},
                        "width": 300, "height": 210}}],
    "edges": [], "viewport": {"x": 500, "y": 380, "zoom": 0.85}, "baseRevision": 0})

def db():
    g = http("GET", f"/api/canvases/{cid}/graph")
    return len(g["nodes"]), len(g["edges"]), g

def dom(pg):
    return pg.evaluate("()=>({nodes:document.querySelectorAll('.react-flow__node').length,"
                       " edges:document.querySelectorAll('.react-flow__edge').length,"
                       " conn:document.querySelectorAll('.react-flow__connectionline').length})")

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
        print("源节点右侧锚点:", [round(x) for x in h])

        # ① 拉线到空白处
        pg.mouse.move(h[0], h[1]); time.sleep(0.4)
        pg.mouse.down(); time.sleep(0.3)
        for i in range(1, 9):
            pg.mouse.move(h[0] + 300*i/8, h[1] + 130*i/8, steps=3); time.sleep(0.14)
        print("① 拉线中: DOM", dom(pg))
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_flow1_dragging.png")

        # ② 松手
        pg.mouse.up(); time.sleep(1.8)
        print("② 松手后: DB 节点/边 =", db()[:2], "| DOM", dom(pg))
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_flow2_released.png")

        # ③ 菜单是否弹出、有哪些项
        menu = pg.evaluate("""()=>{
          const cand=[...document.querySelectorAll('div')]
            .filter(d=>{const r=d.getBoundingClientRect();
                        return r.width>140&&r.width<400&&r.height>80&&
                               d.innerText&&d.innerText.length<400;})
            .map(d=>({w:Math.round(d.getBoundingClientRect().width),
                      h:Math.round(d.getBoundingClientRect().height),
                      cls:(d.className||'').toString().slice(0,40),
                      txt:d.innerText.replace(/\\s+/g,' ').slice(0,80)}))
            .filter(x=>x.h>100);
          return cand.slice(0,4);}""")
        print("③ 松手后浮层:", menu)

        # ④ 点菜单里第一项（尝试建节点）
        clicked = pg.evaluate("""()=>{
          const btns=[...document.querySelectorAll('button')]
            .filter(b=>{const r=b.getBoundingClientRect();
                        return r.width>100&&r.height>18&&r.width<360;});
          const t=btns.find(b=>/文本|图片|视频|脚本/.test(b.textContent||''));
          if(!t) return {ok:false, n:btns.length,
                         sample:btns.slice(0,6).map(b=>b.innerText.trim().slice(0,14))};
          const label=t.innerText.trim().slice(0,20);
          t.click(); return {ok:true, label};}""")
        print("④ 点菜单项:", clicked)
        time.sleep(2.5)

        n, e, g = db()
        print("⑤ 建点后: DB 节点/边 =", (n, e), "| DOM", dom(pg))
        for ed in g["edges"]:
            print("     边:", ed["source"], "→", ed["target"])
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_flow3_created.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{cid}")
    print("\n临时画布已删除")
