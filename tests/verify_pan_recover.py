# -*- coding: utf-8 -*-
"""验证：拖动画布把线移到鼠标位置后，鼠标不动，流动应自动恢复。
（用户 2026-10-18：「抓动画布的时候流动继续显示，停下来显示」）"""
import time, math, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_d2","ratio":"16:9"}).json(); cid=cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={
 "nodes":[
  {"id":"a","type":"text","position":{"x":-400,"y":-120},
   "data":{"title":"A","content":"A","meta":{"touched":True},"width":300,"height":210}},
  {"id":"b","type":"text","position":{"x":300,"y":120},
   "data":{"title":"B","content":"B","meta":{"touched":True},"width":300,"height":210}}],
 "edges":[{"id":"e_x","source":"a","target":"b","sourceHandle":None,"targetHandle":None}],
 "viewport":{"x":560,"y":450,"zoom":0.85},"baseRevision":0}).raise_for_status()
fails=[]
def mid_now(pg):
    return pg.evaluate("""()=>{const e=document.querySelector('.react-flow__edge path[stroke="transparent"]');
      if(!e) return null; const L=e.getTotalLength();const m=e.getScreenCTM();const pt=e.getPointAtLength(L/2);
      return [m.a*pt.x+m.c*pt.y+m.e, m.b*pt.x+m.d*pt.y+m.f];}""")
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1400,"height":900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".canvas-node",timeout=30000); time.sleep(4.5)
        P=lambda:pg.evaluate("()=>document.querySelectorAll('.cv-flow path').length")

        m0=mid_now(pg); print("线中点:",[round(v) for v in m0])
        # ① 鼠标移到线上 → 流动
        pg.mouse.move(round(m0[0]),round(m0[1])); time.sleep(0.7)
        print("① hover 线上:",P(),"→","✓" if P()>0 else "✗")
        if P()==0: fails.append("① hover 不流动")

        # ② 目标点：先让鼠标停在一个空白点
        TX,TY=round(m0[0]),round(m0[1])+230     # 线下方 230px 的空白
        pg.mouse.move(TX,TY); time.sleep(0.6)
        print("② 鼠标移到空白:",P(),"→","✓ 无流动" if P()==0 else "✗")

        # ③ 抓住画布，把线「拉」到鼠标所在位置
        pg.mouse.move(120,780); pg.mouse.down(); time.sleep(0.25)
        # 平移量：让线中点落到 (TX,TY)。抓住点(120,780) -> 松手点(120+d, 780+d)
        # 线会随画布移动 (dx,dy)，需 dx = TX-m0x, dy = TY-m0y
        dx=TX-m0[0]; dy=TY-m0[1]
        steps=14
        for i in range(1,steps+1):
            pg.mouse.move(120+dx*i/steps, 780+dy*i/steps)
            time.sleep(0.03)
        time.sleep(0.25)
        print("③ 拖动画布中:",P(),"(预期 0，线还在移动)")
        pg.mouse.up()
        # 鼠标停回目标点（模拟松手后鼠标静止在别处）——实际用户鼠标在松手点
        pg.mouse.move(TX,TY); time.sleep(0.15)
        m1=mid_now(pg); print("   平移后线中点:",[round(v) for v in m1],"目标:",[TX,TY])
        time.sleep(0.9)
        n=P()
        print("④ 鼠标不动、松手后:",n,"→","✓ 自动恢复流动" if n>0 else "✗ 永久消失")
        if n==0: fails.append("④ 拖动画布后流动不恢复")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_drag_recover.png")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("全部通过 ✓" if not fails else "失败: "+"; ".join(fails)))
