# -*- coding: utf-8 -*-
"""量出待定虚线与「＋」的实际偏差：
  · 松手点（鼠标最后停留处）
  · 「＋」按钮的屏幕位置
  · 虚线末端（圆点）的屏幕位置
三者应该重合。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = c.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

cv = http("POST", "/api/canvases", {"name": "_tmp_pos", "ratio": "16:9"})
cid = cv["id"]
http("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": [{"id": "a", "type": "text", "position": {"x": -260, "y": -80},
               "data": {"title": "源", "content": "源", "meta": {"touched": True},
                        "width": 300, "height": 210}}],
    "edges": [], "viewport": {"x": 560, "y": 420, "zoom": 0.85}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)

        h = pg.evaluate("""()=>{const e=document.querySelector(
            '.react-flow__node[data-id="a"] .react-flow__handle-right');
          const b=e.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")

        # 拉到一个明确的目标点
        TARGET = (900, 520)
        pg.mouse.move(h[0], h[1]); time.sleep(0.4)
        pg.mouse.down(); time.sleep(0.3)
        steps = 10
        for i in range(1, steps + 1):
            pg.mouse.move(h[0] + (TARGET[0]-h[0])*i/steps,
                          h[1] + (TARGET[1]-h[1])*i/steps, steps=3)
            time.sleep(0.12)
        pg.mouse.up()
        time.sleep(1.6)

        r = pg.evaluate("""(target)=>{
          const btn=[...document.querySelectorAll('button')]
            .find(x=>x.title==='展开下游动作');
          const bb=btn? btn.getBoundingClientRect():null;
          const dot=document.querySelector('svg circle');
          const db=dot? dot.getBoundingClientRect():null;
          const path=document.querySelector('svg path[stroke-dasharray]');
          let start=null,end=null;
          if(path){
            const L=path.getTotalLength(); const m=path.getScreenCTM();
            const p0=path.getPointAtLength(0), p1=path.getPointAtLength(L);
            start=[Math.round(m.a*p0.x+m.c*p0.y+m.e), Math.round(m.b*p0.x+m.d*p0.y+m.f)];
            end=[Math.round(m.a*p1.x+m.c*p1.y+m.e), Math.round(m.b*p1.x+m.d*p1.y+m.f)];
          }
          const hb=document.querySelector('.react-flow__node[data-id="a"] .react-flow__handle-right')
                    ?.getBoundingClientRect();
          return {
            target,
            plusCenter: bb? [Math.round(bb.x+bb.width/2), Math.round(bb.y+bb.height/2)]:null,
            plusStyleLeft: btn? btn.style.left+' / '+btn.style.top : null,
            lineStart: start, lineEnd: end,
            dotCenter: db? [Math.round(db.x+db.width/2), Math.round(db.y+db.height/2)]:null,
            handleRight: hb? [Math.round(hb.right), Math.round(hb.top+hb.height/2)]:null,
          };}""", TARGET)

        print("鼠标松手点(目标):", r["target"])
        print("＋ 按钮中心      :", r["plusCenter"], " | style:", r["plusStyleLeft"])
        print("虚线起点        :", r["lineStart"])
        print("节点右锚点      :", r["handleRight"])
        print("虚线末端(圆点)  :", r["lineEnd"], " | circle中心:", r["dotCenter"])
        print()
        if r["plusCenter"] and r["target"]:
            dx = r["plusCenter"][0]-r["target"][0]; dy = r["plusCenter"][1]-r["target"][1]
            print(f"＋ 相对松手点偏移: ({dx:+d}, {dy:+d})", "✓" if abs(dx)<=2 and abs(dy)<=2 else "✗ 偏离")
        if r["lineEnd"] and r["target"]:
            dx = r["lineEnd"][0]-r["target"][0]; dy = r["lineEnd"][1]-r["target"][1]
            print(f"虚线末端相对松手点: ({dx:+d}, {dy:+d})", "✓" if abs(dx)<=3 and abs(dy)<=3 else "✗ 偏离")
        if r["lineStart"] and r["handleRight"]:
            dx = r["lineStart"][0]-r["handleRight"][0]; dy = r["lineStart"][1]-r["handleRight"][1]
            print(f"虚线起点相对锚点: ({dx:+d}, {dy:+d})", "✓" if abs(dx)<=3 and abs(dy)<=3 else "✗ 偏离")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{cid}")
    print("临时画布已删除")
