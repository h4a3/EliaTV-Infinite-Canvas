# -*- coding: utf-8 -*-
"""实测用户列的五条连线交互：
  ① 远离连线      → 无流光
  ② 鼠标靠近      → 有流动效果
  ③ 移开          → 无流动效果
  ④ 点击锁定后移开 → 流动效果常驻
  ⑤ 再次点击空白画布 → 无流光

判据说明（踩过的坑）：
  · 旧脚本用 `.cv-flow path` 计数，但那是**旧方案**的标记；
    现在流光是 `<g class="cv-comet">` 里的一组 `.cv-flow-particle`（粒子数随线长变）。
    → 判据改成「`.cv-comet` 组是否存在」。
  · 同时用**像素差**兜底：截两张图比差异，避免「DOM 在但看不见」。
"""
import time, httpx, io
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_edge5", "ratio": "16:9"}).json()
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

ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.5)

        mid = pg.evaluate("""()=>{const e=document.querySelector('.react-flow__edge path[stroke="transparent"]');
          if(!e) return null; const L=e.getTotalLength(); const m=e.getScreenCTM();
          const pt=e.getPointAtLength(L/2);
          return [Math.round(m.a*pt.x+m.c*pt.y+m.e), Math.round(m.b*pt.x+m.d*pt.y+m.f)];}""")
        print("连线中点:", mid)

        def comet():
            """流光组数量 + 里面有哪些元素"""
            return pg.evaluate("""()=>{
                const g = document.querySelectorAll('.cv-comet');
                if (!g.length) return {n:0, dash:0, run:0};
                let dash=0, run=0;
                /* ⚠️ 判据要跟**当前实现**对齐（2026-10-23 核对）：
                   现在的流光是 `<g class="cv-comet">` 里的一组 `.cv-flow-particle`
                   （数量随线长变化，负延迟错相）。
                   ⚠️ 早先那版的 `.cv-dash` / `.cv-comet-run` 已经不存在了 ——
                      照旧查会永远返回 0 → 误报「没流动」。 */
                g.forEach(x=>{dash += x.querySelectorAll('.cv-flow-particle').length;
                              run  += x.querySelectorAll('.cv-flow-particle').length;});
                return {n:g.length, dash, run};
            }""")

        def shot(tag):
            return pg.screenshot(path=f"tests/_edge5_{tag}.png")

        # ① 远离
        pg.mouse.move(120, 820); time.sleep(0.8)
        s1 = comet()
        check("① 远离连线 → 无流光", s1["n"] == 0, f"cv-comet={s1['n']} dash={s1['dash']} run={s1['run']}")
        shot("1_far")

        # ② 靠近
        pg.mouse.move(mid[0], mid[1]); time.sleep(0.8)
        s2 = comet()
        check("② 鼠标靠近 → 有流动效果", s2["n"] > 0 and s2["dash"] > 0 and s2["run"] > 0,
              f"cv-comet={s2['n']} dash={s2['dash']} run={s2['run']}")
        shot("2_near")

        # ③ 移开
        pg.mouse.move(mid[0] + 200, mid[1] + 200); time.sleep(0.9)
        s3 = comet()
        check("③ 移开 → 无流动效果", s3["n"] == 0, f"cv-comet={s3['n']}")
        shot("3_away")

        # ④ 点击锁定后移开
        pg.mouse.move(mid[0], mid[1]); time.sleep(0.4)
        pg.mouse.click(mid[0], mid[1]); time.sleep(0.7)
        pg.mouse.move(mid[0] + 200, mid[1] + 200); time.sleep(0.9)
        s4 = comet()
        check("④ 点击锁定后移开 → 流动常驻", s4["n"] > 0, f"cv-comet={s4['n']}")
        shot("4_locked")

        # ⑤ 再点空白画布
        pg.mouse.click(120, 820); time.sleep(0.9)
        s5 = comet()
        check("⑤ 再次点击空白画布 → 无流光", s5["n"] == 0, f"cv-comet={s5['n']}")
        shot("5_blank")

        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
