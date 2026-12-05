# -*- coding: utf-8 -*-
"""验证假设：`.canvas-interacting` class 残留 → 流光被 visibility:hidden 掉，
   但底线泛光（锁定态 drop-shadow）不受影响 → **完全吻合用户描述**
   「点击只出现白色泛光，但流动没出现」。

CSS:
  .canvas-interacting .cv-comet { visibility: hidden; }   ← 流光被藏
  .react-flow__edge-path 的 drop-shadow                  ← 泛光不受影响

检查项：
  ① .react-flow 上有没有 canvas-interacting
  ② .react-flow__pane 上有没有 dragging
  ③ 靠近时 .cv-comet 的 computed visibility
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

        def classes(tag):
            s = pg.evaluate("""()=>{
                const root=document.querySelector('.react-flow');
                const pane=document.querySelector('.react-flow__pane');
                const g=document.querySelector('.cv-comet');
                let vis=null, disp=null, anims=[];
                if (g){ const cs=getComputedStyle(g); vis=cs.visibility; disp=cs.display;
                    const d=g.querySelector('.cv-dash');
                    if(d) anims=d.getAnimations().map(a=>a.playState); }
                return {root: root?root.className:null, pane: pane?pane.className:null,
                        comet: g?1:0, vis, disp, anims};
            }""")
            print(f"  [{tag}]")
            print(f"      .react-flow     = {s['root']}")
            print(f"      .react-flow__pane = {s['pane']}")
            print(f"      .cv-comet 存在={s['comet']} visibility={s['vis']} display={s['disp']}")
            print(f"      .cv-dash 动画状态={s['anims']}")
            return s

        print("初始：")
        s0 = classes("载入后")

        # 找到一条屏幕内的边
        info = pg.evaluate("""()=>{
            const out=[];
            document.querySelectorAll('.react-flow__edge').forEach((e,i)=>{
                const p=e.querySelector('path[stroke="transparent"]'); if(!p) return;
                const r=p.getBoundingClientRect();
                const cx=r.left+r.width/2, cy=r.top+r.height/2;
                if(cx>60&&cx<innerWidth-60&&cy>100&&cy<innerHeight-140)
                    out.push({i,cx:Math.round(cx),cy:Math.round(cy),d:e.getAttribute('data-id')});
            });
            return out;}""")
        if not info:
            print("无屏幕内边"); sys.exit(0)
        t = info[0]
        print(f"\n测试边 #{t['i']} ({t['cx']},{t['cy']})")

        print("\n靠近：")
        pg.mouse.move(t['cx'], t['cy']); time.sleep(1.0)
        s1 = classes("靠近后")

        print("\n点击：")
        pg.mouse.click(t['cx'], t['cy']); time.sleep(0.9)
        s2 = classes("点击后")

        # 拖一下画布（会加 canvas-interacting），看能否正常移除
        print("\n拖动画布后（看 class 能否被摘掉）：")
        pg.mouse.move(700, 500); pg.mouse.down()
        pg.mouse.move(760, 540, steps=8); time.sleep(0.3)
        pg.mouse.up(); time.sleep(1.0)
        s3 = classes("拖动画布后")

        print("\n结论：")
        for tag, s in (("载入后", s0), ("靠近后", s1), ("点击后", s2), ("拖动画布后", s3)):
            bad = s['vis'] == 'hidden' or 'canvas-interacting' in (s['root'] or '')
            print(f"   {tag:12} 流光可见={s['vis']!='hidden' and s['comet']>0}  "
                  f"canvas-interacting={'有 ⚠️' if 'canvas-interacting' in (s['root'] or '') else '无 ✓'}")
        b.close()
finally:
    pass
