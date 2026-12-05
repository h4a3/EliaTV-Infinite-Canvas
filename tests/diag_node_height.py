# -*- coding: utf-8 -*-
"""检查各类节点的 DOM 实际高度 vs data.height 是否一致。
不一致的话，吸附（按 DOM 边缘算）落下来的 position 就会有固定偏移。
"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_h", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": 0, "y": 0},
         "data": {"title": "文本", "content": "有内容的文本节点", "meta": {"touched": True},
                  "width": 300, "height": 200}},
        {"id": "i1", "type": "image", "position": {"x": 400, "y": 0},
         "data": {"title": "图片", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
    ],
    "edges": [], "viewport": {"x": 400, "y": 300, "zoom": 1}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)
        r = pg.evaluate("""()=>{
          const out={};
          ['t1','i1'].forEach(id=>{
            const node=document.querySelector('.react-flow__node[data-id="'+id+'"]');
            const card=node.querySelector('.canvas-node');
            const nb=node.getBoundingClientRect(), cb=card.getBoundingClientRect();
            out[id]={nodeH:Math.round(nb.height*100)/100, cardH:Math.round(cb.height*100)/100,
                     nodeW:Math.round(nb.width*100)/100, cardW:Math.round(cb.width*100)/100};
          });
          return out;}""")
        g = http("GET", f"/api/canvases/{CID}/graph")
        data = {n["id"]: (n["data"].get("width"), n["data"].get("height")) for n in g["nodes"]}
        print(f"{'id':5} {'DOM node':>10} {'DOM card':>10} {'data w×h':>14}  高度差")
        for k, v in r.items():
            dw, dh = data[k]
            print(f"{k:5} {v['nodeH']:>10} {v['cardH']:>10} {str(dw)+'×'+str(dh):>14}  "
                  f"{round(v['nodeH']-dh, 2):+}px")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
