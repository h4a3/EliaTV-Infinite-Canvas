# -*- coding: utf-8 -*-
"""验证预览方向自适应 —— 用滚轮平移画布精确摆放，不靠猜 viewport.y。
A. 参考行上方空间充足（>198px）→ 应向上弹
B. 参考行贴近屏幕顶部（上方不足 198px）→ 应改为向下弹，且整块在视口内
"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_flip3", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": -420, "y": 0},
         "data": {"title": "文本", "content": "赛博朋克雨夜，霓虹倒映在积水里",
                  "meta": {"touched": True}, "width": 300, "height": 210}},
        {"id": "i1", "type": "image", "position": {"x": 0, "y": 0},
         "data": {"title": "图片节点", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
    ],
    "edges": [{"id": "e1", "source": "t1", "target": "i1",
               "sourceHandle": None, "targetHandle": None}],
    "viewport": {"x": 500, "y": 300, "zoom": 0.85}, "baseRevision": 0})

def openComposer(pg):
    pg.evaluate("""()=>{
      const el=document.querySelector('.react-flow__node[data-id="i1"] .node-title');
      const b=el.getBoundingClientRect(); const x=b.x+b.width/2,y=b.y+b.height/2;
      const o={bubbles:true,cancelable:true,clientX:x,clientY:y,pointerId:1,
               pointerType:'mouse',button:0,buttons:0,isPrimary:true,detail:2};
      el.dispatchEvent(new PointerEvent('pointerdown',{...o,buttons:1}));
      el.dispatchEvent(new PointerEvent('pointerup',o));
      el.dispatchEvent(new MouseEvent('dblclick',o));
    }""")
    time.sleep(2.0)

def rowTop(pg):
    return pg.evaluate("""()=>{const r=document.querySelector('.node-composer .ref-row');
      if(!r) return null; return Math.round(r.getBoundingClientRect().top);}""")

def probe(pg, tag):
    chip = pg.evaluate("""()=>{const c=document.querySelector('.node-composer .ref-chip-text');
      if(!c) return null; const b=c.getBoundingClientRect();
      return {x:b.x+b.width/2, y:b.y+b.height/2,
              inVp: b.y>=0 && b.bottom<=innerHeight};}""")
    if not chip or not chip["inVp"]:
        print(f"  {tag}: 胶囊不在视口内，跳过"); return None
    pg.mouse.move(chip["x"], chip["y"]); time.sleep(0.5)
    pg.mouse.move(chip["x"]+1, chip["y"]); time.sleep(1.1)
    r = pg.evaluate("""()=>{
      const z=document.querySelector('.node-composer .ref-zoom');
      const row=document.querySelector('.node-composer .ref-row');
      if(!z) return {hasZoom:false};
      const zb=z.getBoundingClientRect(), rb=row.getBoundingClientRect();
      return {hasZoom:true, down:z.classList.contains('ref-zoom-down'),
              rowTop:Math.round(rb.top), zoomTop:Math.round(zb.top), zoomBottom:Math.round(zb.bottom),
              inVp: zb.top>=0 && zb.bottom<=innerHeight,
              above: zb.bottom <= rb.top + 2};}""")
    print(f"  {tag}: {r}")
    return r

def pan(pg, dy):
    pg.evaluate("""(dy)=>{
      const ev=new WheelEvent('wheel',{deltaY:dy, bubbles:true, cancelable:true,
                                       clientX:700, clientY:400});
      document.querySelector('.react-flow__pane').dispatchEvent(ev);}""", dy)
    time.sleep(0.35)

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.0)

        print("A. 上方空间充足：")
        openComposer(pg)
        print("   ref-row top:", rowTop(pg))
        a = probe(pg, "A")
        if a and a.get("hasZoom"):
            print("   →", "✓ 向上弹" if not a["down"] and a["above"] else "✗",
                  "| 视口内:", "✓" if a["inVp"] else "✗")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_flip_mid.png")

        print("\nB. 滚轮平移，把 composer 推到屏幕上方：")
        for _ in range(30):
            cur = rowTop(pg)
            if cur is None or cur < 140:
                break
            pan(pg, min(40, cur - 130))
        rt2 = rowTop(pg)
        print(f"   平移后 ref-row top: {rt2}（预览需 190 + 8 间距 = 198）")
        bb = probe(pg, "B")
        if bb and bb.get("hasZoom"):
            print("   →", "✓ 改为向下弹" if bb["down"] else "✗ 仍向上弹",
                  "| 视口内:", "✓" if bb["inVp"] else "✗")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_flip_top.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
