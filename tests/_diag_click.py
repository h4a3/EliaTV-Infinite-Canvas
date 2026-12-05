# -*- coding: utf-8 -*-
"""诊断：点击线的那一刻，流动到底有没有出现。

观测点（每一步都截图 + 读状态）：
  ① 点击前（远处）      → 应无流动
  ② 鼠标移到线上（未点）→ 应有流动（hover）
  ③ 按下鼠标瞬间        → ?
  ④ 点击完成（未移开）  → 应有流动
  ⑤ 移开                → 锁定应维持流动

同时对照内部状态：
  · edges 数组的 id 列表（看点击是否导致 React Flow 重建边 → id 变 → cleanup 清锁定）
  · edge 的 DOM path 数量
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_click", "ratio": "16:9"}).json()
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
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.5)

        mid = pg.evaluate("""()=>{const e=document.querySelector('.react-flow__edge path[stroke="transparent"]');
          const L=e.getTotalLength(); const m=e.getScreenCTM(); const pt=e.getPointAtLength(L/2);
          return [Math.round(m.a*pt.x+m.c*pt.y+m.e), Math.round(m.b*pt.x+m.d*pt.y+m.f)];}""")
        print("连线中点:", mid)

        def state(tag):
            s = pg.evaluate("""()=>{
                const comet = document.querySelectorAll('.cv-comet').length;
                const edges = [...document.querySelectorAll('.react-flow__edge')].map(e=>({
                    id: e.getAttribute('data-id') || e.id || '(none)',
                    cls: e.getAttribute('class')}));
                return {comet, edges, n: edges.length};
            }""")
            print(f"  [{tag}] cv-comet={s['comet']}  DOM边数={s['n']} ids={[e['id'] for e in s['edges']]}")
            return s

        # ① 远处
        pg.mouse.move(120, 830); time.sleep(0.7)
        state("① 远处")

        # ② 移到线上（不点）
        pg.mouse.move(mid[0], mid[1]); time.sleep(0.8)
        state("② 线上未点")

        # ③ 按下（不松）
        pg.mouse.down(); time.sleep(0.35)
        state("③ 按下瞬间")
        pg.screenshot(path="tests/_click_3_down.png")

        # ④ 松开
        pg.mouse.up(); time.sleep(0.7)
        state("④ 点击完成")
        pg.screenshot(path="tests/_click_4_up.png")

        # ⑤ 移开
        pg.mouse.move(mid[0] + 220, mid[1] + 220); time.sleep(0.9)
        state("⑤ 移开")
        pg.screenshot(path="tests/_click_5_away.png")

        # ⑥ 再点一次线（解锁）后移开
        pg.mouse.move(mid[0], mid[1]); time.sleep(0.4)
        pg.mouse.click(mid[0], mid[1]); time.sleep(0.6)
        pg.mouse.move(mid[0] + 220, mid[1] + 220); time.sleep(0.9)
        state("⑥ 再次点击后移开")

        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
