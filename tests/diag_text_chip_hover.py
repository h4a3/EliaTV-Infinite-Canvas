# -*- coding: utf-8 -*-
"""排查「文本胶囊在，但悬停不弹内容预览」。
场景：文本节点 + AI 生成的图片节点 同时连入目标图片节点。
逐步打：hover 事件是否触发 → textHover 状态 → .ref-zoom 是否渲染 → 位置尺寸。
"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_hv", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": -430, "y": 0},
         "data": {"title": "文本", "content": "赛博朋克风格的雨夜街道，霓虹倒映在积水里，"
                                             "远处摩天大楼的轮廓在雨雾中模糊。",
                  "meta": {"touched": True}, "width": 300, "height": 210}},
        {"id": "i2", "type": "image", "position": {"x": -430, "y": 280},
         "data": {"title": "AI 参考图", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
        {"id": "i1", "type": "image", "position": {"x": 80, "y": 100},
         "data": {"title": "目标图片", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
    ],
    "edges": [
        {"id": "e1", "source": "t1", "target": "i1", "sourceHandle": None, "targetHandle": None},
        {"id": "e2", "source": "i2", "target": "i1", "sourceHandle": None, "targetHandle": None},
    ],
    "viewport": {"x": 560, "y": 380, "zoom": 0.75}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)

        pg.evaluate("""()=>{
          const el=document.querySelector('.react-flow__node[data-id="i1"] .node-title');
          const bb=el.getBoundingClientRect(); const x=bb.x+bb.width/2,y=bb.y+bb.height/2;
          const o={bubbles:true,cancelable:true,clientX:x,clientY:y,pointerId:1,
                   pointerType:'mouse',button:0,buttons:0,isPrimary:true,detail:2};
          el.dispatchEvent(new PointerEvent('pointerdown',{...o,buttons:1}));
          el.dispatchEvent(new PointerEvent('pointerup',o));
          el.dispatchEvent(new MouseEvent('dblclick',o));}""")
        time.sleep(2.5)

        info = pg.evaluate("""()=>{
          const comp=document.querySelector('.node-composer');
          const chip=comp?.querySelector('.ref-chip-text');
          if(!chip) return {err:'no chip'};
          const b=chip.getBoundingClientRect();
          return {cx:b.x+b.width/2, cy:b.y+b.height/2, w:Math.round(b.width), h:Math.round(b.height),
                  inVp: b.y>=0 && b.bottom<=innerHeight && b.x>=0 && b.right<=innerWidth,
                  vh: innerHeight, vw: innerWidth,
                  chipHTML: chip.outerHTML.slice(0,180),
                  rowTop: Math.round(chip.closest('.ref-row').getBoundingClientRect().top),
                  noclip: comp.classList.contains('composer-noclip')};}""")
        print("胶囊信息:", info)
        if info.get("err"):
            b.close(); raise SystemExit

        # 在页面上挂 mousemove 日志，确认 mouseenter 到底有没有触发
        pg.evaluate("""()=>{
          window.__ev=[];
          const c=document.querySelector('.node-composer .ref-chip-text');
          if(!c) return;
          ['mouseenter','mouseover','pointerenter','mouseleave'].forEach(t=>
            c.addEventListener(t, ()=>window.__ev.push(t)));
        }""")

        if not info["inVp"]:
            print("胶囊不在视口内，先平移画布把它带进来")
            for _ in range(30):
                cur = pg.evaluate("()=>{const c=document.querySelector('.node-composer .ref-chip-text');"
                                  "if(!c) return null; return Math.round(c.getBoundingClientRect().y);}")
                if cur is None or (cur >= 100 and cur <= 700):
                    break
                d = 60 if cur < 100 else -60
                pg.evaluate("""(dy)=>{document.querySelector('.react-flow__pane')
                    .dispatchEvent(new WheelEvent('wheel',{deltaY:dy,bubbles:true,cancelable:true,
                                                        clientX:700,clientY:500}));}""", d)
                time.sleep(0.35)
            info = pg.evaluate("""()=>{const c=document.querySelector('.node-composer .ref-chip-text');
              if(!c) return {}; const b=c.getBoundingClientRect();
              return {cx:b.x+b.width/2, cy:b.y+b.height/2,
                      inVp: b.y>=0&&b.bottom<=innerHeight&&b.x>=0&&b.right<=innerWidth,
                      rowTop:Math.round(c.closest('.ref-row').getBoundingClientRect().top)};}""")
            print("平移后:", info)

        pg.mouse.move(info["cx"]-30, info["cy"]-30)
        time.sleep(0.4)
        pg.mouse.move(info["cx"], info["cy"])
        time.sleep(0.3)
        pg.mouse.move(info["cx"]+1, info["cy"])
        time.sleep(1.3)

        r = pg.evaluate("""()=>{
          const comp=document.querySelector('.node-composer');
          const z=comp?.querySelector('.ref-zoom');
          const box=comp?.querySelector('.ref-text-box');
          const zb=z?.getBoundingClientRect();
          const rb=comp?.querySelector('.ref-row')?.getBoundingClientRect();
          return {events: window.__ev,
                  hasZoom: !!z, hasBox: !!box,
                  down: z?.classList.contains('ref-zoom-down') || false,
                  zoomRect: zb? [Math.round(zb.x),Math.round(zb.y),Math.round(zb.width),Math.round(zb.height)]:null,
                  rowTop: rb? Math.round(rb.top):null,
                  inVp: zb? (zb.top>=0&&zb.bottom<=innerHeight):null,
                  boxText: box? (box.textContent||'').slice(0,30):null,
                  noclip: comp?.classList.contains('composer-noclip')};}""")
        for k, v in r.items():
            print(f"  {k}: {v}")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_hv.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
