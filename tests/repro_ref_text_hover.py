# -*- coding: utf-8 -*-
"""复现：图片节点参考行里的「文本胶囊」悬停不弹出内容预览。
做法：文本节点 + 图片节点连上线 → 打开图片节点 composer → 悬停 .ref-chip-text
逐项检查：hover 事件是否触发、textHover 状态、.ref-zoom-text 是否渲染、位置尺寸。
"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_refhover", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": -420, "y": 0},
         "data": {"title": "文本", "content": "赛博朋克风格的雨夜街道，霓虹灯倒映在积水里，"
                                             "远处摩天大楼的轮廓在雨雾中模糊。",
                  "meta": {"touched": True}, "width": 300, "height": 210}},
        {"id": "i1", "type": "image", "position": {"x": 60, "y": 60},
         "data": {"title": "图片", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
    ],
    "edges": [{"id": "e1", "source": "t1", "target": "i1",
               "sourceHandle": None, "targetHandle": None}],
    "viewport": {"x": 480, "y": 360, "zoom": 0.8}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)

        # 打开图片节点 composer（双击标题栏）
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

        chip = pg.evaluate("""()=>{
          const c=document.querySelector('.node-composer .ref-chip-text');
          if(!c) return null;
          const b=c.getBoundingClientRect();
          return {x:b.x+b.width/2, y:b.y+b.height/2,
                  w:b.width, h:b.height,
                  offsetLeft: c.offsetLeft,
                  parentCls: c.parentElement.className,
                  rowCls: c.closest('.ref-row') ? c.closest('.ref-row').className : null};}""")
        print("文本胶囊:", chip)
        if not chip:
            print("没找到文本胶囊"); b.close(); raise SystemExit

        pg.mouse.move(chip["x"], chip["y"])
        time.sleep(1.2)
        # 再动一下，确保触发 mouseenter
        pg.mouse.move(chip["x"]+1, chip["y"])
        time.sleep(1.2)

        r = pg.evaluate("""()=>{
          const comp=document.querySelector('.node-composer');
          const z=comp?.querySelector('.ref-zoom-text');
          const box=comp?.querySelector('.ref-text-box');
          const row=comp?.querySelector('.ref-row');
          const noclip = comp?.classList.contains('composer-noclip');
          const rb = row?.getBoundingClientRect();
          const zb = z?.getBoundingClientRect();
          const bb = box?.getBoundingClientRect();
          return {
            noclip,
            hasZoom: !!z, hasBox: !!box,
            zoomRect: zb ? [Math.round(zb.x),Math.round(zb.y),Math.round(zb.width),Math.round(zb.height)] : null,
            boxRect: bb ? [Math.round(bb.x),Math.round(bb.y),Math.round(bb.width),Math.round(bb.height)] : null,
            boxText: box ? (box.textContent||'').slice(0,40) : null,
            rowRect: rb ? [Math.round(rb.x),Math.round(rb.y),Math.round(rb.width),Math.round(rb.height)] : null,
            zoomStyle: z?.getAttribute('style') || null,
            zoomClass: z?.className || null,
            rowOverflow: row ? getComputedStyle(row).overflow : null,
            trackOverflow: row ? getComputedStyle(row.querySelector('.ref-track')).overflow : null,
            viewport: [innerWidth, innerHeight],
          };
        }""")
        for k, v in r.items():
            print(f"  {k}: {v}")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_refhover.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
