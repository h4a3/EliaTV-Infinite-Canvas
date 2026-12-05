# -*- coding: utf-8 -*-
import time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_a2","ratio":"16:9"}).json(); cid=cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={
 "nodes":[
  {"id":"a","type":"text","position":{"x":-400,"y":-120},
   "data":{"title":"A","content":"A","meta":{"touched":True},"width":300,"height":210}},
  {"id":"b","type":"text","position":{"x":300,"y":120},
   "data":{"title":"B","content":"B","meta":{"touched":True},"width":300,"height":210}}],
 "edges":[{"id":"e_z","source":"a","target":"b","sourceHandle":None,"targetHandle":None}],
 "viewport":{"x":560,"y":450,"zoom":0.85},"baseRevision":0}).raise_for_status()
fails=[]
def mid(pg):
    return pg.evaluate("""()=>{const e=document.querySelector('.react-flow__edge path[stroke="transparent"]');
      if(!e) return null;const L=e.getTotalLength();const m=e.getScreenCTM();const pt=e.getPointAtLength(L/2);
      return [m.a*pt.x+m.c*pt.y+m.e,m.b*pt.x+m.d*pt.y+m.f];}""")
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1400,"height":900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".canvas-node",timeout=30000); time.sleep(4.5)
        P=lambda:pg.evaluate("()=>document.querySelectorAll('.cv-flow path').length")
        IA=lambda:pg.evaluate("()=>document.querySelector('.react-flow')?.classList.contains('canvas-interacting')")
        SC=lambda:pg.evaluate("()=>!!document.querySelector('.edge-scissor')")

        m=mid(pg); MX,MY=round(m[0]),round(m[1])
        # ① 停住不动 3s
        pg.mouse.move(120,820); time.sleep(0.5); pg.mouse.move(MX,MY); time.sleep(0.5)
        s=[P() for _ in range(20)]; ok=min(s)>0 and max(s)==min(s)
        print(f"① 停住不动3s: min={min(s)} max={max(s)} →",'✓' if ok else '✗'); fails+=[] if ok else ['1']
        # ② 抖动出剪刀
        t0=time.time()
        while time.time()-t0<1.4:
            pg.mouse.move(MX+2,MY); time.sleep(0.075); pg.mouse.move(MX,MY+2); time.sleep(0.075)
        ok=SC(); print("② 抖动1.4s出剪刀 →",'✓' if ok else '✗'); fails+=[] if ok else ['2']
        pg.mouse.move(120,830); time.sleep(0.5)
        # ③ 拖动画布：粒子消失 + interacting 挂上；松手后不 interacting
        pg.mouse.move(MX,MY); time.sleep(0.5); n0=P()
        pg.mouse.move(120,780); pg.mouse.down(); time.sleep(0.2)
        for i in range(1,11): pg.mouse.move(120+i*9,780+i*5); time.sleep(0.02)
        time.sleep(0.25)
        d_ia, d_p = IA(), P()
        pg.mouse.up(); time.sleep(0.7)
        u_ia = IA()
        ok = (n0>0) and d_ia and d_p==0 and not u_ia
        print(f"③ 拖动画布: 前={n0} 中(ia={d_ia},粒子={d_p}) 后(ia={u_ia}) →",'✓ 拖动隐藏/松手解锁' if ok else '✗')
        fails+=[] if ok else ['3']
        # ④ 回到线上 → 恢复
        m=mid(pg); MX,MY=round(m[0]),round(m[1])
        pg.mouse.move(MX,MY); time.sleep(0.7); n=P(); ok=n>0
        print(f"④ 松手后回线上: 粒子={n} →",'✓' if ok else '✗'); fails+=[] if ok else ['4']
        # ⑤ 点空白结束
        pg.mouse.click(130,835); time.sleep(0.7); pg.mouse.move(135,830); time.sleep(0.4)
        n=P(); ok=n==0; print(f"⑤ 点空白: 粒子={n} →",'✓' if ok else '✗'); fails+=[] if ok else ['5']
        # ⑥ 锁定 + 拖动画布隐藏 + 松手恢复
        m=mid(pg); MX,MY=round(m[0]),round(m[1])
        pg.mouse.move(MX,MY); time.sleep(0.4); pg.mouse.click(MX,MY); time.sleep(0.4)
        pg.mouse.move(MX+180,MY+180); time.sleep(0.5); n=P()
        ok1=n>0; print(f"⑥ 锁定后移开: 粒子={n} →",'✓' if ok1 else '✗'); fails+=[] if ok1 else ['6']
        pg.mouse.move(120,780); pg.mouse.down(); time.sleep(0.2)
        for i in range(1,11): pg.mouse.move(120+i*8,780+i*6); time.sleep(0.02)
        time.sleep(0.25); dp=P(); ia=IA(); pg.mouse.up(); time.sleep(0.7)
        uia=IA(); m=mid(pg); MX,MY=round(m[0]),round(m[1])
        pg.mouse.move(MX,MY); time.sleep(0.7); rp=P()
        ok = dp==0 and ia and not uia and rp>0
        print(f"   锁定线: 拖动中粒子={dp} ia={ia} | 松手ia={uia} | 回线上粒子={rp} →",'✓' if ok else '✗')
        fails+=[] if ok else ['7']
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_all_final.png")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("✅ 全部通过" if not fails else "❌ 失败: "+", ".join(fails)))
