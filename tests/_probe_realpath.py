# -*- coding: utf-8 -*-
"""用**路径上的真实点**（不是包围盒中心）来测点击。

上一版用 `getBoundingClientRect()` 的中心 → 对长曲线边来说，
中心可能离路径很远 → 鼠标根本没碰到线 → 判定混乱。

正确做法：沿 path 采样，找**真的**落在路径上的屏幕点
（用 elementFromPoint 验证该点下面确实是这条边的 path）。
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

        # 沿每条 path 采样，找屏幕内、且下方确实是该 path 的点
        cands = pg.evaluate("""()=>{
            const out=[];
            document.querySelectorAll('.react-flow__edge').forEach((e,i)=>{
                const p=e.querySelector('path[stroke="transparent"]'); if(!p) return;
                const L=p.getTotalLength(); if(!L) return;
                const m=p.getScreenCTM(); if(!m) return;
                for(let k=1;k<=20;k++){
                    const pt=p.getPointAtLength(L*k/21);
                    const x=m.a*pt.x+m.c*pt.y+m.e, y=m.b*pt.x+m.d*pt.y+m.f;
                    if(x<80||x>innerWidth-80||y<100||y>innerHeight-140) continue;
                    const el=document.elementFromPoint(x,y);
                    if(el && el.tagName==='path' && el.closest('.react-flow__edge')===e){
                        out.push({i,x:Math.round(x),y:Math.round(y),d:e.getAttribute('data-id')});
                        break;
                    }
                }
            });
            return out;}""")
        print(f"找到 {len(cands)} 条可真实命中的边\n")
        print(f"{'#':>3} {'靠近':>4} {'点击':>4} {'移开':>4} {'锁定':>4}  id")
        print("-" * 78)

        for t in cands[:8]:
            pg.mouse.move(60, 900); time.sleep(0.45)
            pg.mouse.click(60, 900); time.sleep(0.35)

            pg.mouse.move(t['x'], t['y']); time.sleep(0.85)
            n_near = pg.evaluate("()=>document.querySelectorAll('.cv-comet').length")
            pg.mouse.click(t['x'], t['y']); time.sleep(0.85)
            n_click = pg.evaluate("()=>document.querySelectorAll('.cv-comet').length")
            n_lock = pg.evaluate("""()=>{let n=0;
                document.querySelectorAll('.react-flow__edge-path').forEach(p=>{
                    if((getComputedStyle(p).filter||'').includes('drop-shadow')) n++;}); return n;}""")
            pg.mouse.move(t['x'] + 330, t['y'] + 270); time.sleep(0.9)
            n_away = pg.evaluate("()=>document.querySelectorAll('.cv-comet').length")

            mark = ""
            if n_near == 0: mark = "  ← 靠近无反应"
            elif n_away == 0: mark = "  ← 点击后流动消失"
            print(f"{t['i']:>3} {n_near:>4} {n_click:>4} {n_away:>4} {n_lock:>4}  {t['d']}{mark}")

        b.close()
finally:
    pass
