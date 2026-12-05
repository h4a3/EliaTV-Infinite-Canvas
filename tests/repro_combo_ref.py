# -*- coding: utf-8 -*-
"""复现用户场景：
  文本节点 t1 ──→ 目标图片节点 new（先连，文本胶囊正常）
  再从「有数据的图片节点」old ──→ new（图片缩略图出来了，但文本胶囊没了）
"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
row = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()
FID = row[0]

c = http("POST", "/api/canvases", {"name": "_tmp_combo", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": -420, "y": 0},
         "data": {"title": "文本", "content": "赛博朋克风格的雨夜街道，霓虹灯倒映在积水里",
                  "meta": {"touched": True}, "width": 300, "height": 210}},
        {"id": "old", "type": "image", "position": {"x": -420, "y": 300},
         "data": {"title": "有数据的图片节点", "content": "", "meta": {},
                  "fileId": FID, "width": 320, "height": 180}},
        {"id": "new", "type": "image", "position": {"x": 60, "y": 120},
         "data": {"title": "目标图片节点", "content": "", "meta": {},
                  "width": 320, "height": 180}},
    ],
    "edges": [
        {"id": "e1", "source": "t1", "target": "new", "sourceHandle": None, "targetHandle": None},
    ],
    "viewport": {"x": 500, "y": 380, "zoom": 0.8}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)

        def clickNodeBlank(nid):
            r = pg.evaluate("""(id)=>{const e=document.querySelector('.react-flow__node[data-id="'+id+'"] .canvas-node');
              if(!e) return null; const b=e.getBoundingClientRect();
              return [b.x + b.width - 10, b.y + 5];}""", nid)
            if r: pg.mouse.click(r[0], r[1])
            time.sleep(1.6)

        def probe(tag):
            r = pg.evaluate("""()=>{
              const comp=document.querySelector('.node-composer');
              if(!comp) return {err:'no composer'};
              const chips=[...comp.querySelectorAll('.ref-chip')].map(e=>({
                cls: e.className.includes('ref-chip-text') ? 'TEXT' : 'IMG',
                title: (e.title||'').slice(0,24)}));
              return {refRow: !!comp.querySelector('.ref-row'), chips,
                      textChips: comp.querySelectorAll('.ref-chip-text').length,
                      imgChips: comp.querySelectorAll('.ref-chip:not(.ref-chip-text)').length,
                      hint: comp.querySelector('.ref-hint')?.textContent || null,
                      rowCount: comp.querySelectorAll('.ref-row').length};}""")
            print(f"  {tag}: {r}")
            return r

        print("① 只有文本节点连线时：")
        clickNodeBlank("new")
        a = probe("结果")

        print("\n② 再从「有数据的图片节点」连线过来：")
        # 在浏览器里加这条线（模拟用户拖线），走前端真实路径
        pg.evaluate("""()=>window.dispatchEvent(new CustomEvent('canvas:connect',
          {detail:{fromId:'old', toId:'new'}}))""")
        time.sleep(2.0)
        bb = probe("结果")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_combo.png")

        g = http("GET", f"/api/canvases/{CID}/graph")
        print("\n库里的边:", [(e['source'], e['target']) for e in g['edges']])
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
