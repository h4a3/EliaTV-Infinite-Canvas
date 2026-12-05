# -*- coding: utf-8 -*-
"""诊断：中部场景悬停文本胶囊为何没弹预览。"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_d2", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": -420, "y": 0},
         "data": {"title": "文本", "content": "赛博朋克雨夜，霓虹倒映在积水里",
                  "meta": {"touched": True}, "width": 300, "height": 210}},
        {"id": "i_mid", "type": "image", "position": {"x": 60, "y": 300},
         "data": {"title": "中部图片", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
    ],
    "edges": [{"id": "e1", "source": "t1", "target": "i_mid",
               "sourceHandle": None, "targetHandle": None}],
    "viewport": {"x": 480, "y": 500, "zoom": 0.85}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.0)
        pg.evaluate("""()=>{
          const el=document.querySelector('.react-flow__node[data-id="i_mid"] .node-title');
          const bb=el.getBoundingClientRect(); const x=bb.x+bb.width/2,y=bb.y+bb.height/2;
          const o={bubbles:true,cancelable:true,clientX:x,clientY:y,pointerId:1,
                   pointerType:'mouse',button:0,buttons:0,isPrimary:true,detail:2};
          el.dispatchEvent(new PointerEvent('pointerdown',{...o,buttons:1}));
          el.dispatchEvent(new PointerEvent('pointerup',o));
          el.dispatchEvent(new MouseEvent('dblclick',o));}""")
        time.sleep(2.0)

        print("composer 存在:", pg.evaluate("()=>!!document.querySelector('.node-composer')"))
        print("ref-row 存在 :", pg.evaluate("()=>!!document.querySelector('.node-composer .ref-row')"))
        print("text chip 数 :", pg.evaluate("()=>document.querySelectorAll('.node-composer .ref-chip-text').length"))
        print("img chip 数  :", pg.evaluate("()=>document.querySelectorAll('.node-composer .ref-chip:not(.ref-chip-text)').length"))
        print("ref-row rect :", pg.evaluate("""()=>{const r=document.querySelector('.node-composer .ref-row');
          if(!r) return null; const b=r.getBoundingClientRect();
          return [Math.round(b.x),Math.round(b.y),Math.round(b.width),Math.round(b.height)];}"""))

        chip = pg.evaluate("""()=>{const c=document.querySelector('.node-composer .ref-chip-text');
          if(!c) return null; const b=c.getBoundingClientRect();
          return [b.x+b.width/2, b.y+b.height/2];}""")
        print("chip 坐标    :", chip)
        if chip:
            pg.mouse.move(chip[0], chip[1]); time.sleep(0.5)
            pg.mouse.move(chip[0]+1, chip[1]); time.sleep(1.2)
            print("hover 后 ref-zoom:", pg.evaluate("()=>!!document.querySelector('.node-composer .ref-zoom')"))
            print(":hover 命中    :", pg.evaluate("""()=>{const c=document.querySelector('.node-composer .ref-chip-text');
              return c ? c.matches(':hover') : null;}"""))
            print("命中元素        :", pg.evaluate("""()=>{const e=document.elementFromPoint(%f,%f);
              return e ? (e.className||'').toString().slice(0,60) : null;}""" % (chip[0], chip[1])))
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_d2.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("已清理")
