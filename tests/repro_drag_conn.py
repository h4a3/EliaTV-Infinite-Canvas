# -*- coding: utf-8 -*-
"""真实路径复现：节点先由后端建好，然后在浏览器里**手动拖锚点连线**，
检查图片节点对话框里的文本胶囊是否出现。
对比：① 手动拖出来的线  ② 库里的线（已知正常）
"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_drag", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": 0, "y": 0},
         "data": {"title": "文本", "content": "赛博朋克风格的雨夜街道",
                  "meta": {"touched": True}, "width": 300, "height": 200}},
        {"id": "i1", "type": "image", "position": {"x": 480, "y": 0},
         "data": {"title": "图片", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
    ],
    "edges": [], "viewport": {"x": 380, "y": 360, "zoom": 0.9}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".react-flow__handle", state="attached", timeout=30000)
        time.sleep(4.5)

        handles = pg.evaluate("""()=>Array.from(document.querySelectorAll('.react-flow__handle'))
          .map(h=>{const b=h.getBoundingClientRect();
            return {cls:h.className.slice(0,60), nid:h.closest('.react-flow__node')?.getAttribute('data-id'),
                    type:h.classList.contains('source')?'source':'target',
                    x:Math.round(b.x+b.width/2), y:Math.round(b.y+b.height/2)};})""")
        print("锚点:", handles)

        src = next((h for h in handles if h['nid']=='t1' and h['type']=='source'), None)
        dst = next((h for h in handles if h['nid']=='i1' and h['type']=='target'), None)
        print("src:", src, "\ndst:", dst)
        if src and dst:
            pg.mouse.move(src['x'], src['y']); time.sleep(0.3)
            pg.mouse.down(); time.sleep(0.2)
            pg.mouse.move((src['x']+dst['x'])//2, (src['y']+dst['y'])//2, steps=10); time.sleep(0.2)
            pg.mouse.move(dst['x'], dst['y'], steps=10); time.sleep(0.3)
            pg.mouse.up()
            time.sleep(2.0)

        e = pg.evaluate("""()=>({
          edges: Array.from(document.querySelectorAll('.react-flow__edge'))
                 .map(x=>x.getAttribute('data-testid')||x.id),
          edgeCount: window.__rf_edges__ || null,
        })""")
        print("画布上的线:", e)

        g = http("GET", f"/api/canvases/{CID}/graph")
        print("库里存下来的边:", [(x['source'], x['target']) for x in g['edges']])

        # 双击图片节点标题 → 对话框
        pg.evaluate("""()=>{
          const el=document.querySelector('.react-flow__node[data-id="i1"] .node-title');
          if(!el) return;
          const b=el.getBoundingClientRect(); const x=b.x+b.width/2,y=b.y+b.height/2;
          const o={bubbles:true,cancelable:true,clientX:x,clientY:y,pointerId:1,
                   pointerType:'mouse',button:0,buttons:0,isPrimary:true,detail:2};
          el.dispatchEvent(new PointerEvent('pointerdown',{...o,buttons:1}));
          el.dispatchEvent(new PointerEvent('pointerup',o));
          el.dispatchEvent(new MouseEvent('dblclick',o));
        }""")
        time.sleep(2.2)
        r = pg.evaluate("""()=>{
          const comp=document.querySelector('.node-composer');
          if(!comp) return {err:'no composer'};
          return {refRow: !!comp.querySelector('.ref-row'),
                  textChips: comp.querySelectorAll('.ref-chip-text').length,
                  imgChips: comp.querySelectorAll('.ref-chip:not(.ref-chip-text)').length,
                  hint: comp.querySelector('.ref-hint')?.textContent || null};
        }""")
        print("\n对话框参考行:", r)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_drag.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
