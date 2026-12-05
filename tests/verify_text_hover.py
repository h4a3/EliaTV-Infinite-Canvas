# -*- coding: utf-8 -*-
"""验证悬停预览：文本节点 + 图片节点同时连入时，
  ① 悬停**文本胶囊** → 弹出文本内容预览
  ② 从图片胶囊**移过去** → 预览不闪断（这是之前"没反应"的根因）
"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_hv2", "ratio": "16:9"})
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

def zoomState(pg):
    return pg.evaluate("""()=>{
      const comp=document.querySelector('.node-composer');
      const z=comp?.querySelector('.ref-zoom');
      const box=comp?.querySelector('.ref-text-box');
      const zb=z?.getBoundingClientRect();
      return {hasZoom:!!z, isText:!!box,
              text:(box?.textContent||'').slice(0,24),
              rect: zb?[Math.round(zb.x),Math.round(zb.y),Math.round(zb.width),Math.round(zb.height)]:null,
              inVp: zb? (zb.top>=0&&zb.bottom<=innerHeight&&zb.left>=0&&zb.right<=innerWidth):null};}""")

def chipPos(pg, sel):
    return pg.evaluate("""(s)=>{const c=document.querySelector('.node-composer '+s);
      if(!c) return null; const b=c.getBoundingClientRect();
      return [b.x+b.width/2, b.y+b.height/2];}""", sel)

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

        # 保证胶囊在视口内
        for _ in range(30):
            y = pg.evaluate("()=>{const c=document.querySelector('.node-composer .ref-chip-text');"
                            "return c? Math.round(c.getBoundingClientRect().y):null;}")
            if y is None or (120 <= y <= 780):
                break
            pg.evaluate("""(dy)=>{document.querySelector('.react-flow__pane')
                .dispatchEvent(new WheelEvent('wheel',{deltaY:dy,bubbles:true,cancelable:true,
                                                    clientX:700,clientY:500}));}""",
                        70 if y < 120 else -70)
            time.sleep(0.35)

        # 把胶囊移到视口中部（composer 在节点下方，必须确认胶囊真的能点到）
        for _ in range(60):
            y = pg.evaluate("()=>{const c=document.querySelector('.node-composer .ref-chip-text');"
                            "return c? Math.round(c.getBoundingClientRect().y):null;}")
            if y is None:
                break
            if 200 <= y <= 700:
                break
            # 用真实滚轮事件驱动 React Flow 的视口平移（合成 wheel 无效）
            d = 120 if y < 200 else -120
            pg.mouse.move(700, 500)
            pg.mouse.wheel(0, d)
            time.sleep(0.25)

        tpos = chipPos(pg, ".ref-chip-text")
        ipos = chipPos(pg, ".ref-chip:not(.ref-chip-text)")
        print("文本胶囊:", tpos, " 图片胶囊:", ipos)
        if not tpos or not (0 <= tpos[1] <= 1000):
            print("胶囊仍不在视口内，测试场景无法成立"); b.close(); raise SystemExit

        print("\n① 直接悬停文本胶囊：")
        pg.mouse.move(tpos[0] - 60, tpos[1]); time.sleep(0.4)
        pg.mouse.move(tpos[0], tpos[1]); time.sleep(0.3)
        pg.mouse.move(tpos[0] + 1, tpos[1]); time.sleep(1.2)
        r1 = zoomState(pg)
        print("  ", r1)
        print("   →", "✓ 弹出文本预览" if r1["isText"] else "✗ 没弹出")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_hv2_text.png")

        print("\n② 从图片胶囊移到文本胶囊（之前会闪断的场景）：")
        pg.mouse.move(400, 400); time.sleep(0.6)
        pg.mouse.move(ipos[0], ipos[1]); time.sleep(0.3)
        pg.mouse.move(ipos[0] + 1, ipos[1]); time.sleep(0.8)
        before = zoomState(pg)
        print("   在图片胶囊上:", {k: before[k] for k in ('hasZoom','isText')})
        # 连续移动到文本胶囊，中间不停顿（模拟真实鼠标划过）
        pg.mouse.move((ipos[0] + tpos[0]) / 2, ipos[1], steps=6); time.sleep(0.12)
        pg.mouse.move(tpos[0], tpos[1], steps=4); time.sleep(0.5)
        mid = zoomState(pg)
        print("   移到一半:", {k: mid[k] for k in ('hasZoom','isText')})
        pg.mouse.move(tpos[0] + 1, tpos[1]); time.sleep(1.0)
        r2 = zoomState(pg)
        print("   落到文本:", r2)
        print("   →", "✓ 预览正常（未闪断）" if r2["isText"] else "✗ 预览丢了")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_hv2_cross.png")

        print("\n③ 移出参考行，预览应关闭：")
        pg.mouse.move(700, 300); time.sleep(0.8)
        r3 = zoomState(pg)
        print("  ", {k: r3[k] for k in ('hasZoom','isText')})
        print("   →", "✓ 已关闭" if not r3["hasZoom"] else "✗ 仍挂着")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
