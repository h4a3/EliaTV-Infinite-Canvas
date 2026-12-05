"""验证连线流光速度（用户 2026-10-21：「流动速度太快了需要变慢」）。

做法：逐帧量一条 .cv-flow-particle 的 stroke-dashoffset，换算成实际移动速度(px/s)，
     与 FLOW_CONFIG.speed 对照。同时统计**同时可见的粒子数**——
     太快时三颗粒子连成一条实线（像电流），变慢后应该能看出「一串光点在跑」。

跑法：.venv/Scripts/python.exe tools/probe_flow_speed.py
"""
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "d11ea02b04e9"

# 在页面里挂一个 rAF 循环，连续采样 dashoffset 与动画时长
SAMPLER = """
() => {
  window.__flow = null;
  const p = document.querySelector('.cv-flow-particle');
  if (!p) return 'no-particle';
  const cs = getComputedStyle(p);
  const dur = parseFloat(cs.animationDuration) || 0;
  const cycle = parseFloat((cs.getPropertyValue('--cv-cycle') || '420').replace('px','')) || 420;
  window.__flow = { dur, cycle, samples: [] };
  const loop = () => {
    const el = document.querySelector('.cv-flow-particle');
    if (el) {
      const v = parseFloat(getComputedStyle(el).strokeDashoffset) || 0;
      window.__flow.samples.push([performance.now(), v]);
    }
    if (window.__flow && window.__flow.running) requestAnimationFrame(loop);
  };
  window.__flow.running = true;
  requestAnimationFrame(loop);
  return { dur, cycle };
}
"""


def main() -> int:
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/#/c/{CANVAS}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3500)

        # ⚠️ 先 fitView：连线可能在视口外（实测中点 x=-157/y=959）→ 移不到，粒子也不渲染。
        pg.evaluate(
            """() => {
              const el = document.querySelector('.react-flow__renderer');
              const k = Object.keys(el).find(k => k.startsWith('__reactFiber'));
              return !!k;
            }"""
        )
        # 用 React Flow 的 controls 按钮做 fitView（最稳，不依赖实例）
        for sel in ('button[title*="适应" i]', 'button[aria-label*="fit" i]',
                    '.react-flow__controls-fitview'):
            b = pg.query_selector(sel)
            if b:
                b.click()
                break
        pg.wait_for_timeout(900)

        # ⚠️ 流光是**按需播放**的（FlowEdge 里 `{playing && <FlowParticles/>}`），
        #    悬停/锁定才渲染粒子。所以要先把鼠标**真实移动**到连线上（走真实命中检测），
        #    单纯 dispatch mouseover 不一定触发（命中半径另有判定）。
        spot = pg.evaluate(
            """() => {
              const es = [...document.querySelectorAll('.react-flow__edge')];
              for (const e of es) {
                const p = e.querySelector('path');
                if (!p) continue;
                const L = p.getTotalLength ? p.getTotalLength() : 0;
                if (L < 40) continue;
                const pt = p.getPointAtLength(L / 2);
                const m = p.getScreenCTM();
                if (!m) continue;
                const x = pt.x * m.a + pt.y * m.c + m.e;
                const y = pt.x * m.b + pt.y * m.d + m.f;
                const r = document.elementFromPoint(x, y);
                return { x, y, hit: r ? (r.getAttribute('class') || r.tagName) : 'null' };
              }
              return null;
            }"""
        )
        print("连线中点:", spot)
        if spot:
            pg.mouse.move(spot["x"] - 30, spot["y"] - 30)
            pg.wait_for_timeout(200)
            pg.mouse.move(spot["x"], spot["y"], steps=6)
            pg.wait_for_timeout(700)
        info = pg.evaluate(SAMPLER)
        if info == "no-particle" or not info:
            print("!! 画布上没有流光粒子（可能没有连线）")
            br.close()
            return 2

        print(f"动画时长 duration = {info['dur']}s")
        print(f"周期 cycle = {info['cycle']}px")
        print(f"→ 实际速度 = cycle / duration = {round(info['cycle'] / info['dur'], 1)} px/s")
        print(f"（FLOW_CONFIG.speed 现在应为 110 px/s）")

        pg.wait_for_timeout(2600)
        data = pg.evaluate("() => { window.__flow.running = false; return window.__flow.samples }")
        pg.evaluate("() => { window.__flow = null }")

        # 用相邻采样算瞬时速度（dashoffset 每帧变化量 / 时间差）
        speeds = []
        for i in range(1, len(data)):
            t0, v0 = data[i - 1]
            t1, v1 = data[i]
            dt = (t1 - t0) / 1000.0
            if dt <= 0.005:
                continue
            speeds.append(abs(v1 - v0) / dt)
        if speeds:
            avg = sum(speeds) / len(speeds)
            mx = max(speeds)
            print()
            print(f"实测 {len(speeds)} 帧：平均 {avg:.1f}px/s，峰值 {mx:.1f}px/s")
            ok = abs(avg - 110) < 25
            print(f"→与配置值 110 偏差 {abs(avg - 110):.1f}  {'OK' if ok else '不一致'}")
            print()
            print(f"参考：旧值 205 px/s → 现在 {avg:.0f}px/s，约慢 {205 / max(avg, 1):.1f} 倍")

        # 同一时刻有多少颗粒子同时可见（3 颗、间距=size 52px）
        vis = pg.evaluate(
            """() => {
              const ps = [...document.querySelectorAll('.cv-flow-particle')];
              return { total: ps.length, dur: ps[0] ? getComputedStyle(ps[0]).animationDuration : null };
            }"""
        )
        print(f"\n同一线上粒子数：{vis['total']}（每颗亮段 52px，间距 = cycle/3）")
        # 截图：把鼠标停在线上（粒子正在播），拍两张间隔 0.4s 看位移
        if spot:
            pg.mouse.move(spot["x"], spot["y"])
            pg.wait_for_timeout(300)
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tools/flow_a.png")
            pg.wait_for_timeout(450)
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tools/flow_b.png")
            print("截图: tools/flow_a.png / flow_b.png（间隔 0.45s）")
        br.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())