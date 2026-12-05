# -*- coding: utf-8 -*-
"""验证假设：用户系统开了「减少动态效果」→ prefers-reduced-motion: reduce
   → CSS 把 .cv-comet 整组 display:none → **流光完全不可见**。

症状会完全吻合用户描述：
  「鼠标靠近 没有流动效果」「点击线 没有流动效果」
（DOM 里 .cv-comet 存在，但 display:none → 用户什么都看不到）

对照跑两遍：默认 vs 模拟 reduce。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_rm", "ratio": "16:9"}).json()
cid = cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [
        {"id": "a", "type": "text", "position": {"x": -400, "y": -120},
         "data": {"title": "A", "content": "A", "meta": {"touched": True},
                  "width": 300, "height": 210}},
        {"id": "b", "type": "text", "position": {"x": 300, "y": 120},
         "data": {"title": "B", "content": "B", "meta": {"touched": True},
                  "width": 300, "height": 210}},
    ],
    "edges": [{"id": "e_ui", "source": "a", "target": "b",
               "sourceHandle": None, "targetHandle": None}],
    "viewport": {"x": 560, "y": 450, "zoom": 0.85}, "baseRevision": 0}).raise_for_status()

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        for mode in (None, "reduce"):
            pg = b.new_page(viewport={"width": 1400, "height": 900},
                            reduced_motion=mode)
            pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(3.5)

            mid = pg.evaluate("""()=>{const e=document.querySelector('.react-flow__edge path[stroke="transparent"]');
              const L=e.getTotalLength(); const m=e.getScreenCTM(); const pt=e.getPointAtLength(L/2);
              return [Math.round(m.a*pt.x+m.c*pt.y+m.e), Math.round(m.b*pt.x+m.d*pt.y+m.f)];}""")

            # 移到线上
            pg.mouse.move(mid[0], mid[1]); time.sleep(0.8)
            info = pg.evaluate("""()=>{
                const g = document.querySelector('.cv-comet');
                const media = matchMedia('(prefers-reduced-motion: reduce)').matches;
                if (!g) return {media, present:false};
                const cs = getComputedStyle(g);
                const dash = g.querySelector('.cv-dash');
                const dcs = dash ? getComputedStyle(dash) : null;
                return {media, present:true, display:cs.display, opacity:cs.opacity,
                        visibility:cs.visibility,
                        dashAnim: dcs ? dcs.animationName : null,
                        dashDisplay: dcs ? dcs.display : null};
            }""")
            print(f"\n=== reduced_motion={mode} ===")
            print(f"  prefers-reduced-motion:reduce 匹配 = {info['media']}")
            print(f"  .cv-comet 存在={info['present']} display={info.get('display')} "
                  f"visibility={info.get('visibility')}")
            print(f"  .cv-dash animation={info.get('dashAnim')} display={info.get('dashDisplay')}")

            # 像素差：动没动
            def frames(n=3):
                out = []
                for i in range(n):
                    out.append(pg.screenshot(clip={"x": mid[0]-140, "y": mid[1]-100,
                                                   "width": 280, "height": 200}))
                    time.sleep(0.17)
                return out
            fs = frames()
            same = all(fs[i] == fs[i+1] for i in range(len(fs)-1))
            print(f"  相邻帧是否完全相同 = {same}  →  "
                  f"{'❌ 画面静止（用户看不到流动）' if same else '✓ 画面在动（有流动）'}")
            pg.screenshot(path=f"tests/_rm_{mode}.png")
            pg.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
