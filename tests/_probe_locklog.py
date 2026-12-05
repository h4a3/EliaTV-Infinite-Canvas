# -*- coding: utf-8 -*-
"""读 window.__edgeLocked / __edgeLockedLog，看点击时锁定集合到底发生了什么。

这能区分两种可能：
  A. toggleEdgeLocked 根本没被调用 → 点击没进我们的处理器
  B. 调用了，但紧接着被别处清掉（重挂载 cleanup / unlockAllEdges）
"""
import time, httpx, sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)
CANVAS = sys.argv[1] if len(sys.argv) > 1 else "ecb208ce9754"

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CANVAS}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.5)
        pg.evaluate("()=>{document.querySelector('.react-flow__controls-fitview')?.click();}")
        time.sleep(2.5)

        pt = pg.evaluate("""()=>{
            const cands=[];
            for(const e of document.querySelectorAll('.react-flow__edge')){
                const p=e.querySelector('path[stroke="transparent"]');
                if(!p) continue;
                const L=p.getTotalLength(); const m=p.getScreenCTM();
                if(!L||!m) continue;
                const N=600;
                for(let k=0;k<N;k++){
                    const q=p.getPointAtLength(L*k/N);
                    const x=m.a*q.x+m.c*q.y+m.e, y=m.b*q.x+m.d*q.y+m.f;
                    if(x<50||x>innerWidth-50||y<80||y>innerHeight-50) continue;
                    const el=document.elementFromPoint(x,y);
                    if(el && el.closest('.react-flow__edge')===e){
                        cands.push({x:Math.round(x),y:Math.round(y),id:e.getAttribute('data-id')});
                        break;
                    }
                }
            }
            return cands.length ? cands[0] : null;}""")
        if not pt:
            print("找不到点"); b.close(); sys.exit(0)
        print(f"目标线 {pt['id']} 点({pt['x']},{pt['y']})\n")

        def snap(tag):
            s = pg.evaluate("""()=>({
                locked: window.__edgeLocked ? [...window.__edgeLocked] : 'NO-SET',
                log: window.__edgeLockedLog ? [...window.__edgeLockedLog] : 'NO-LOG',
                comet: document.querySelectorAll('.cv-comet').length,
            })""")
            print(f"  [{tag}]")
            print(f"      edgeLocked = {s['locked']}")
            print(f"      log        = {s['log']}")
            print(f"      comet      = {s['comet']}")
            return s

        pg.mouse.move(25, 935); time.sleep(0.9)
        snap("远离")
        pg.mouse.move(pt['x'], pt['y']); time.sleep(1.0)
        snap("靠近")
        pg.mouse.click(pt['x'], pt['y']); time.sleep(0.2)
        snap("点击后 0.2s")
        pg.wait_for_timeout(600)
        snap("点击后 0.8s")
        pg.mouse.move(pt['x']+340, pt['y']+270); time.sleep(1.0)
        snap("移开")
        b.close()
finally:
    pass
