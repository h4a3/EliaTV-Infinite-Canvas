# -*- coding: utf-8 -*-
"""逐条测试真实画布上**每一条**屏幕内的边，找出哪些边「点击后流动消失」。

上一版只测了第 1 条（正常）→ 说明不是全局问题，是特定边。
逐条测：靠近 → 点击 → 移开，看每条边的表现。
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
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(5.0)

        info = pg.evaluate("""()=>{
            const out=[];
            document.querySelectorAll('.react-flow__edge').forEach((e,i)=>{
                const p=e.querySelector('path[stroke="transparent"]'); if(!p) return;
                const r=p.getBoundingClientRect();
                const cx=r.left+r.width/2, cy=r.top+r.height/2;
                if(cx>60&&cx<innerWidth-60&&cy>100&&cy<innerHeight-140)
                    out.push({i,cx:Math.round(cx),cy:Math.round(cy),
                              d:e.getAttribute('data-id'),
                              sw:p.getAttribute('stroke-width')});
            });
            return out;}""")
        print(f"屏幕内的边 {len(info)} 条\n")
        print(f"{'#':>3} {'靠近':>4} {'点击':>4} {'移开':>4}  {'锁定':>4}  id")
        print("-" * 78)

        for t in info:
            # 点空白清场
            pg.mouse.move(60, 900); time.sleep(0.5)
            pg.mouse.click(60, 900); time.sleep(0.4)

            pg.mouse.move(t['cx'], t['cy']); time.sleep(0.8)
            n_near = pg.evaluate("()=>document.querySelectorAll('.cv-comet').length")
            pg.mouse.click(t['cx'], t['cy']); time.sleep(0.8)
            n_click = pg.evaluate("()=>document.querySelectorAll('.cv-comet').length")
            n_lock = pg.evaluate("""()=>{let n=0;
                document.querySelectorAll('.react-flow__edge-path').forEach(p=>{
                    if((getComputedStyle(p).filter||'').includes('drop-shadow')) n++;}); return n;}""")
            pg.mouse.move(t['cx'] + 320, t['cy'] + 280); time.sleep(0.9)
            n_away = pg.evaluate("()=>document.querySelectorAll('.cv-comet').length")

            mark = ""
            if n_near == 0:
                mark = "  ← 靠近就没反应"
            elif n_away == 0:
                mark = "  ← 点击后流动消失（BUG）"
            print(f"{t['i']:>3} {n_near:>4} {n_click:>4} {n_away:>4}  {n_lock:>4}  {t['d']}{mark}")

        b.close()
finally:
    pass
