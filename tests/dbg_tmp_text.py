# -*- coding: utf-8 -*-
"""调试：临时画布文本节点点击后，composer 到底有没有出现。"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

def http(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())

c = http("POST", "/api/canvases", {"name": "_tmp_dbg", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [{"id": "t1", "type": "text", "position": {"x": 0, "y": 0},
               "data": {"title": "测试", "content": "", "meta": {}}}],
    "edges": [], "viewport": {"x": 500, "y": 250, "zoom": 1}, "baseRevision": 0,
})
try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}")
        time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(3.0)
        r = pg.evaluate("""()=>{const el=document.querySelector('.react-flow__node');
          const b=el.querySelector('.canvas-node').getBoundingClientRect();
          return {cx:b.x+b.width/2, cy:b.y+b.height/2, cls:el.className};}""")
        print("点击前:", r)
        pg.mouse.click(30, 700)   # 先点一下空白 pane，确保画布获得焦点
        time.sleep(0.5)
        pg.mouse.click(r["cx"], r["cy"])
        time.sleep(2.2)
        st = pg.evaluate("""()=>({
          nodeCls: document.querySelector('.react-flow__node')?.className,
          composer: !!document.querySelector('.node-composer'),
          nodeHtml: document.querySelector('.react-flow__node .canvas-node')?.innerHTML.slice(0,600),
        })""")
        print("点击后:", json.dumps(st, ensure_ascii=False, indent=1)[:1500])
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_tmp_dbg.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
