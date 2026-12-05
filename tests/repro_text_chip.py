# -*- coding: utf-8 -*-
"""复现：文本节点 → 连线 → 图片节点，参考行里的文本胶囊是否出现。
场景：
  A. 先有图片节点，后连文本
  B. 先有文本节点，后建图片节点再连
只读验证，测完删画布。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = __import__("sqlite3").connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_txtchip", "ratio": "16:9"})
CID = c["id"]
# 文本节点 + 图片节点 + 一条 text -> image 的连线
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": -420, "y": 0},
         "data": {"title": "文本", "content": "赛博朋克风格的雨夜街道",
                  "meta": {"touched": True}, "width": 300, "height": 200}},
        {"id": "i1", "type": "image", "position": {"x": 60, "y": 0},
         "data": {"title": "图片", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
    ],
    "edges": [{"id": "e1", "source": "t1", "target": "i1",
               "sourceHandle": None, "targetHandle": None}],
    "viewport": {"x": 420, "y": 340, "zoom": 0.9}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)

        st = pg.evaluate("""()=>({
          nodes: Array.from(document.querySelectorAll('.react-flow__node'))
                 .map(e=>({id:e.getAttribute('data-id'), cls:e.className.slice(0,60)})),
          edges: document.querySelectorAll('.react-flow__edge').length,
        })""")
        print("DOM:", st)

        # 双击图片节点标题 → 叫出对话框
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
          return {
            refRow: !!comp.querySelector('.ref-row'),
            textChips: comp.querySelectorAll('.ref-chip-text').length,
            imgChips: comp.querySelectorAll('.ref-chip:not(.ref-chip-text)').length,
            hint: comp.querySelector('.ref-hint')?.textContent || null,
            rowHTML: comp.querySelector('.ref-row')?.outerHTML.slice(0,260) || null,
          };
        }""")
        print("\n参考行:", r)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_txtchip.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
