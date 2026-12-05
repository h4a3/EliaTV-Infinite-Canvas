# -*- coding: utf-8 -*-
"""诊断：单击文本节点为什么没选中。"""
import time, json, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(method, path, body=None):
    r = _cli.request(method, BASE + path, json=body); r.raise_for_status(); return r.json()

c = http("POST", "/api/canvases", {"name": "_tmp_sel", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [{"id": "t1", "type": "text", "position": {"x": 0, "y": 0},
               "data": {"title": "文本", "content": "", "meta": {}, "width": 320, "height": 210}}],
    "edges": [], "viewport": {"x": 400, "y": 300, "zoom": 1}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}")
        time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(3.5)

        r = pg.evaluate("""()=>{const el=document.querySelector('.react-flow__node');
          const b=el.getBoundingClientRect();
          const cx=b.x+b.width/2, cy=b.y+b.height/2;
          const hit=document.elementFromPoint(cx,cy);
          return {cx, cy, hit: hit?.className?.toString().slice(0,60), hitTag: hit?.tagName};}""")
        print("点击位置命中:", r)

        # 直接在节点上派发完整 pointer 序列
        pg.evaluate("""()=>{
          const el=document.querySelector('.react-flow__node');
          const b=el.getBoundingClientRect();
          const x=b.x+b.width/2, y=b.y+b.height/2;
          const opt={bubbles:true, cancelable:true, clientX:x, clientY:y, pointerId:1,
                     pointerType:'mouse', button:0, buttons:1, isPrimary:true};
          el.dispatchEvent(new PointerEvent('pointerdown', opt));
          window.dispatchEvent(new PointerEvent('pointerup', {...opt, buttons:0}));
          el.dispatchEvent(new MouseEvent('click', {...opt, buttons:0}));
        }""")
        time.sleep(1.5)
        st = pg.evaluate("""()=>({
          cls: document.querySelector('.react-flow__node')?.className,
          composer: !!document.querySelector('.node-composer'),
        })""")
        print("派发事件后:", st)

        # 真实鼠标单击
        pg.mouse.click(r["cx"], r["cy"])
        time.sleep(1.5)
        st2 = pg.evaluate("""()=>({
          cls: document.querySelector('.react-flow__node')?.className,
          composer: !!document.querySelector('.node-composer'),
        })""")
        print("真实单击后:", st2)

        # 分两次 down/up（更贴近 Playwright click，但中间有停顿避免 dblclick）
        pg.evaluate("()=>document.querySelector('.react-flow__pane')?.dispatchEvent(new MouseEvent('mousedown',{bubbles:true}))")
        time.sleep(0.8)
        pg.mouse.move(r["cx"], r["cy"])
        time.sleep(0.4)
        pg.mouse.down(); time.sleep(0.06); pg.mouse.up()
        time.sleep(1.5)
        st3 = pg.evaluate("""()=>({
          cls: document.querySelector('.react-flow__node')?.className,
          composer: !!document.querySelector('.node-composer'),
        })""")
        print("移动后 down/up:", st3)

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_sel.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
