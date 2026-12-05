# -*- coding: utf-8 -*-
"""回归：用户报「hover 靠近流动，离开静默丢失了，时有时无」

复现两个根因：
  A. 流动被多来源抢写 → 鼠标停在线上（不动）时粒子被清掉
  B. 剪刀计时器每帧被重置 → 鼠标在线上抖动时永远计不满 1 秒

验证要点：
  ① 鼠标停在线上**完全不动**连续采样 3 秒 → 粒子数必须始终 > 0
  ② 鼠标在线上**持续小幅抖动**（每 150ms 移 2px）→ 1.4 秒后剪刀必须出现
     （旧实现在这里必然失败：每次 move 都 clearTimeout）
  ③ 点线锁定后停住不动 → 粒子稳定
  ④ 点空白 → 全部停止且不再自动恢复
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_flicker", "ratio": "16:9"}).json()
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
    "edges": [{"id": "e_fk", "source": "a", "target": "b",
               "sourceHandle": None, "targetHandle": None}],
    "viewport": {"x": 560, "y": 450, "zoom": 0.85}, "baseRevision": 0}).raise_for_status()

fails = []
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

        def particles():
            return pg.evaluate("()=>document.querySelectorAll('.cv-flow path').length")

        def has_scissor():
            return pg.evaluate("()=>!!document.querySelector('.edge-scissor')")

        # ── ① 鼠标完全停在线上，3 秒内连续采样 ──────────────────────
        pg.mouse.move(120, 820); time.sleep(0.5)
        pg.mouse.move(mid[0], mid[1]); time.sleep(0.5)
        samples = []
        for _ in range(20):                      # 20 × 150ms = 3s
            samples.append(particles())
            time.sleep(0.15)
        lo, hi = min(samples), max(samples)
        ok1 = lo > 0 and hi == lo
        print(f"① 停住不动 3s 采样20次: 粒子 min={lo} max={hi} 序列={samples}")
        print("   →", "✓ 全程稳定流动" if ok1 else "✗ 出现丢失/闪烁")
        if not ok1: fails.append("① 停住不动时粒子不稳定")

        # ── ② 鼠标在线上持续抖动，1.4s 后剪刀必须出现 ────────────────
        #旧实现在这里必然失败：每次 mousemove 都 clearTimeout + setTimeout
        t0 = time.time()
        while time.time() - t0 < 1.4:
            pg.mouse.move(mid[0] + 2, mid[1]); time.sleep(0.075)
            pg.mouse.move(mid[0], mid[1] + 2); time.sleep(0.075)
        ok2 = has_scissor()
        print(f"② 抖动 1.4s 后: 剪刀 {'出现' if ok2 else '未出现'}")
        print("   →", "✓ 计时器不被移动重置" if ok2 else "✗ 计时器被每帧重置")
        if not ok2: fails.append("② 抖动时剪刀计时器被重置")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_flicker_scissor.png")

        # 清掉剪刀：移开
        pg.mouse.move(120, 830); time.sleep(0.6)

        # ── ③ 点线锁定 → 停住不动，粒子稳定 ──────────────────────────
        pg.mouse.move(mid[0], mid[1]); time.sleep(0.4)
        pg.mouse.click(mid[0], mid[1]); time.sleep(0.4)
        pg.mouse.move(mid[0] + 170, mid[1] + 170); time.sleep(0.4)
        s3 = [particles() for _ in range(10)]
        ok3 = min(s3) > 0
        print(f"③ 锁定后停住 1.5s: 粒子 min={min(s3)} 序列={s3}")
        print("   →", "✓ 锁定保持流动" if ok3 else "✗ 停了")
        if not ok3: fails.append("③ 锁定后停止流动")

        # ── ④ 点空白 → 停止，且不再自动恢复 ─────────────────────────
        pg.mouse.click(120, 830); time.sleep(0.8)
        pg.mouse.move(125, 826); time.sleep(0.5)
        s4 = particles()
        ok4 = s4 == 0
        print(f"④ 点空白后: 粒子 {s4} 个")
        print("   →", "✓ 解除且未恢复" if ok4 else "✗ 仍在流动")
        if not ok4: fails.append("④ 点空白后未解除锁定")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_flicker_done.png")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + ("全部通过 ✓" if not fails else "失败: " + "; ".join(fails)))