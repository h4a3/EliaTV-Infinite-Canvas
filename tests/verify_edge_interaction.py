# -*- coding: utf-8 -*-
"""验证连线交互：
  ① 鼠标靠近线 → 流动；移开 → 停止
  ② 点击线 → 锁定流动；点空白 → 停止
  ③ 线上停留 2 秒 → 浮出剪刀按钮
  ④ 点剪刀 → 断开连线
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_edgeui", "ratio": "16:9"}).json()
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

        # 连线中点（屏幕坐标）
        mid = pg.evaluate("""()=>{const e=document.querySelector('.react-flow__edge path[stroke="transparent"]');
          if(!e) return null; const L=e.getTotalLength(); const m=e.getScreenCTM();
          const pt=e.getPointAtLength(L/2);
          return [Math.round(m.a*pt.x+m.c*pt.y+m.e), Math.round(m.b*pt.x+m.d*pt.y+m.f)];}""")
        print("连线中点:", mid)

        def particles():
            # ⚠️ 判据已更新（2026-10-21）：流光改成 BeefTV 结构后，
            #    旧的 `.cv-flow path` 标记**不存在了**（那个是更早的 dasharray 方案），
            #    照旧查会永远返回 0 → 全部误报「没流动」。
            #    现在流光组是 `<g class="cv-comet">`（内含 .cv-dash 虚线 + .cv-comet-run 彗星）。
            return pg.evaluate("()=>document.querySelectorAll('.cv-comet').length")

        # ① 远离 → 无粒子
        pg.mouse.move(120, 820); time.sleep(0.6)
        print(f"\n① 远离连线: 粒子 {particles()} 个", "→ ✓ 无流动" if particles() == 0 else "✗")

        # ② 靠近线 → 流动
        pg.mouse.move(mid[0], mid[1]); time.sleep(0.7)
        near = particles()
        print(f"② 靠近连线: 粒子 {near} 个", "→ ✓ 开始流动" if near > 0 else "✗")

        # ③ 移开 → 停止
        pg.mouse.move(mid[0] + 160, mid[1] + 160); time.sleep(0.7)
        away = particles()
        print(f"③ 移开: 粒子 {away} 个", "→ ✓ 停止" if away == 0 else "✗ 仍在流动")

        # ④ 点击线 → 锁定
        pg.mouse.move(mid[0], mid[1]); time.sleep(0.5)
        pg.mouse.click(mid[0], mid[1]); time.sleep(0.6)
        pg.mouse.move(mid[0] + 170, mid[1] + 170); time.sleep(0.7)
        locked = particles()
        print(f"④ 点击后移开: 粒子 {locked} 个", "→ ✓ 锁定保持流动" if locked > 0 else "✗ 停了")

        # ⑤ 点空白 → 解除锁定
        pg.mouse.click(120, 830); time.sleep(0.8)
        unl = particles()
        print(f"⑤ 点空白: 粒子 {unl} 个", "→ ✓ 解除锁定" if unl == 0 else "✗")

        # ⑥ 停留 2 秒 → 剪刀
        pg.mouse.move(mid[0], mid[1]); time.sleep(0.3)
        time.sleep(2.6)
        has_sc = pg.evaluate("()=>!!document.querySelector('.edge-scissor')")
        box = pg.evaluate("""()=>{const s=document.querySelector('.edge-scissor');
          if(!s) return null; const r=s.getBoundingClientRect();
          return [Math.round(r.x),Math.round(r.y),Math.round(r.width)];}""")
        print(f"⑥ 停留 2.6s: 剪刀 {box}", "→ ✓ 出现" if has_sc else "✗ 未出现")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_edge_scissor.png")

        # ⑦ 点剪刀 → 断线
        if box:
            pg.mouse.click(box[0] + box[2] / 2, box[1] + box[2] / 2); time.sleep(1.5)
            dom = pg.evaluate("()=>document.querySelectorAll('.react-flow__edge').length")
            g = c.get(f"{BASE}/api/canvases/{cid}/graph").json()
            print(f"⑦ 点剪刀后: DOM edge {dom} / 库 {len(g['edges'])}",
                  "→ ✓ 已断开" if dom == 0 and len(g["edges"]) == 0 else "✗")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
    print("已清理")
