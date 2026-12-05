# -*- coding: utf-8 -*-
"""用源码里加的 `window.__flowDbg` 探针，看点击线时 onGlobalDown 走哪个分支。

dbg = { down, lock, unlock, last }
  down   = pointerdown 总次数
  lock   = 命中「点线 → 锁定」分支的次数
  unlock = 落到「点别处 → 解除锁定」分支的次数
  last   = 最后一次的判定详情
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

        # 找可点的点（沿 path 密集采样，取相邻采样点屏幕距离最小的那个）
        pt = pg.evaluate("""()=>{
            const out=[];
            document.querySelectorAll('.react-flow__edge').forEach((e,i)=>{
                const base=e.querySelector('.react-flow__edge-path');
                if(!base) return;
                const L=base.getTotalLength(); const m=base.getScreenCTM();
                if(!L||!m) return;
                const N=400; let best=1e9, bpt=null;
                for(let k=0;k<N;k++){
                    const q=base.getPointAtLength(L*k/N);
                    const sx=m.a*q.x+m.c*q.y+m.e, sy=m.b*q.x+m.d*q.y+m.f;
                    if(sx<40||sx>innerWidth-40||sy<70||sy>innerHeight-40) continue;
                    const q2=base.getPointAtLength(L*(k+1)/N);
                    const s2x=m.a*q2.x+m.c*q2.y+m2(m,q2), sy2=m.b*q2.x+m.d*q2.y+m.f;
                    const d=Math.hypot(s2x-sx, sy2-sy);
                    if(d<best){ best=d; bpt=[Math.round(sx),Math.round(sy)]; }
                }
                if(bpt && best<=1.5) out.push({i,x:bpt[0],y:bpt[1],id:e.getAttribute('data-id')});
            });
            return out;
        }""".replace("s2x=m.a*q2.x+m.c*q2.y+m2(m,q2)", "s2x=m.a*q2.x+m.c*q2.y+m.e"))

        if not pt:
            print("找不到可点的点"); b.close(); sys.exit(0)
        print(f"找到 {len(pt)} 条可点的边")
        t = pt[0]
        print(f"测试 #{t['i']} ({t['x']},{t['y']}) {t['id']}")

        pg.evaluate("()=>{window.__flowDbg={down:0,lock:0,unlock:0,last:''};}")

        def dbg(tag):
            s = pg.evaluate("""()=>{
                const d=window.__flowDbg||{};
                let locked=0;
                document.querySelectorAll('.react-flow__edge-path').forEach(x=>{
                    if((getComputedStyle(x).filter||'').includes('drop-shadow')) locked++;});
                return {dbg:{...d}, comet:document.querySelectorAll('.cv-comet').length, locked};
            }""")
            print(f"  [{tag}] comet={s['comet']} 锁定={s['locked']} "
                  f"down={s['dbg'].get('down')} lock={s['dbg'].get('lock')} "
                  f"unlock={s['dbg'].get('unlock')}")
            print(f"        last = {s['dbg'].get('last')}")
            return s

        pg.mouse.move(30, 920); time.sleep(0.6)
        pg.mouse.move(t['x'], t['y']); time.sleep(1.0)
        dbg("靠近")
        pg.mouse.click(t['x'], t['y']); time.sleep(0.9)
        dbg("点击后")
        pg.mouse.move(t['x']+330, t['y']+250); time.sleep(0.9)
        dbg("移开")
        b.close()
finally:
    pass
