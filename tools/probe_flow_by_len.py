"""验证「流光速度随线长变化」（用户 2026-10-21：线越长流速越快，线越短流速越慢）。

做法：造一张临时画布放 3 对节点（短线/中线/长线），
     在页面内挂**一个** rAF 采样器，按 edge 序号分组记录
     (时间, dashoffset, duration, cycle)，2.6s 后取回。
     鼠标沿三条线来回扫，保证都在播。

     实测速度 = dashoffset 逐帧变化率（排除周期回绕那一帧）。

跑法：.venv/Scripts/python.exe tools/probe_flow_by_len.py
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
REF = 420.0          # 与 FLOW_CONFIG.refLength 一致
SPEED_BASE = 110.0
MIN_S, MAX_S = 55.0, 340.0
GAP_T = 260.0      # FLOW_CONFIG.particleGap

INSTALL_SAMPLER = """
() => {
  window.__sp = {}; const t0 = performance.now();
  const loop = () => {
    const edges = [...document.querySelectorAll('.react-flow__edge')];
    edges.forEach((g, gi) => {
      const p = g.querySelector('.cv-flow-particle');
      if (!p) return;
      const cs = getComputedStyle(p);
      (window.__sp['e' + gi] = window.__sp['e' + gi] || []).push([
        performance.now(),
        parseFloat(cs.strokeDashoffset) || 0,
        parseFloat(cs.animationDuration) || 0,
        parseFloat((cs.getPropertyValue('--cv-cycle') || '0').replace('px', '')) || 0,
        g.querySelectorAll('.cv-flow-particle').length,
      ]);
    });
    if (performance.now() - t0 < 2600) requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}
"""

LENS = """
() => [...document.querySelectorAll('.react-flow__edge')].map((g) => {
      const p = g.querySelector('path');
      const L = p && p.getTotalLength ? p.getTotalLength() : 0;
      return Math.round(L);
    })
"""

MIDPOINTS = """
() => [...document.querySelectorAll('.react-flow__edge')].map((g) => {
      const p = g.querySelector('path');
      if (!p) return null;
      const L = p.getTotalLength();
      const pt = p.getPointAtLength(L / 2);
      const m = p.getScreenCTM();
      if (!m) return null;
      return { x: pt.x * m.a + pt.y * m.c + m.e, y: pt.x * m.b + pt.y * m.d + m.f };
    }).filter(Boolean)
"""


def main() -> int:
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__flowlen", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    files = api.get("/api/files").json()
    fid = next((f["id"] for f in (files.get("files") or []) if f.get("kind") == "image"), None)
    if not fid:
        api.delete(f"/api/canvases/{cid}")
        raise SystemExit("!! 没有图片素材")

    W, H = 240, 150
    nodes, edges = [], []
    # 三对节点：间距 60（短线）/ 420（中线）/ 1400（长线）
    layout = [(0, 0), (60, 0), (0, 300), (420, 300), (0, 640), (1400, 640)]
    for i, (x, y) in enumerate(layout):
        nodes.append({"id": f"n{i}", "type": "image", "position": {"x": x, "y": y},
                      "data": {"title": f"n{i}", "fileId": fid, "width": W, "height": H}})
    for k, (a, b) in enumerate([(0, 1), (2, 3), (4, 5)]):
        edges.append({"id": f"e{k}", "source": f"n{a}", "target": f"n{b}"})
    api.put(f"/api/canvases/{cid}/graph", json={"nodes": nodes, "edges": edges})

    fails = []
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/")
        pg.wait_for_timeout(3000)
        pg.evaluate(f"() => {{ location.hash = '#/c/{cid}?t={int(time.time()*1000)}' }}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(1600)
        # fitView 让三条线都在视口内
        for sel in (".react-flow__controls-fitview", 'button[title*="fit" i]'):
            b = pg.query_selector(sel)
            if b:
                b.click()
                break
        pg.wait_for_timeout(900)

        pts = pg.evaluate(MIDPOINTS)
        lens = pg.evaluate(LENS)
        print(f"边的中点：{len(pts)}条，弧长：{lens}")
        pg.evaluate(INSTALL_SAMPLER)
        # 采样期间鼠标沿各线中点来回扫，让它们都进入播放态
        for _ in range(10):
            for q in pts:
                pg.mouse.move(q["x"] - 24, q["y"] - 24)
                pg.wait_for_timeout(30)
                pg.mouse.move(q["x"], q["y"], steps=2)
                pg.wait_for_timeout(55)
        pg.wait_for_timeout(400)
        raw = pg.evaluate("() => window.__sp || {}")
        # 每条边实际渲染了几颗粒子（播放中的边才有粒子）
        pg_counts = pg.evaluate(
            """() => {
              const out = {};
              document.querySelectorAll('.react-flow__edge').forEach((g, gi) => {
                out[gi] = g.querySelectorAll('.cv-flow-particle').length;
              });
              return out;
            }"""
        )
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tools/flow_by_len.png")
        br.close()

    print(f"采到的边：{ {k: len(v) for k, v in raw.items()} }")
    print(f"颗数：{pg_counts}")
    print()
    print(f"{'边':>5}{'弧长':>8}{'cycle':>8}{'dur(s)':>9}{'实测速':>9}{'公式速':>9}  判定")
    print("-" * 66)
    rows = []
    for i, arc in enumerate(lens):
        npart_known = pg_counts.get(i, 0)
        arr = raw.get(f"e{i}") or []
        if len(arr) < 8:
            print(f"  e{i:<3}{arc:>8}{'—':>8}{'—':>9}{'未采样':>9}{round(min(max(SPEED_BASE*arc/REF, MIN_S), MAX_S)):>9}  跳过")
            continue
        vs = []
        for j in range(1, len(arr)):
            dt = (arr[j][0] - arr[j - 1][0]) / 1000.0
            d = abs(arr[j][1] - arr[j - 1][1])
            if dt > 0.005 and d < 60:          # 排除周期回绕那一帧
                vs.append(d / dt)
        real = sum(vs) / len(vs) if vs else 0.0
        durs = sorted({round(a[2], 3) for a in arr if a[2] > 0})
        dur = durs[len(durs) // 2] if durs else 0.0
        cycle = round(arr[0][3])
        want = min(max(SPEED_BASE * arc / REF, MIN_S), MAX_S)
        # 实际颗数：采样器每帧取的是每条 edge 的**第一颗**粒子，这里直接查 DOM
        npart = max((a[4] for a in arr), default=npart_known)
        want_n = max(2, min(6, round(cycle / GAP_T)))
        rows.append((arc, real, want, npart))
        ok = abs(real - want) < max(30, want * 0.35) and npart == want_n
        print(f"  e{i:<3}{arc:>8}{cycle:>8}{dur:>9.2f}{round(real):>9}{round(want):>9}"
              f"   颗数 {npart}(期望{want_n})  {'OK' if ok else '偏差大'}")
        if abs(real - want) >= max(30, want * 0.35):
            fails.append(f"弧长{arc}px 实测{real:.0f} vs 公式{want:.0f}")
        if npart != want_n:
            fails.append(f"弧长{arc}px 颗数 {npart} vs 期望 {want_n}")

    print()
    if len(rows) >= 2:
        rows.sort()
        mono = all(rows[i][1] <= rows[i + 1][1] + 15 for i in range(len(rows) - 1))
        print("速度 vs 线长：", " → ".join(f"{r[0]}px: {r[1]:.0f}px/s/{r[3]}颗" for r in rows))
        print(f"→ 越长越快：{'是 ✓' if mono else '否 ✗'}")
        if not mono:
            fails.append("速度未随线长单调递增")
    else:
        fails.append("采样到的边不足 2 条")
        print("→ 采样不足，无法判断单调性")

    api.delete(f"/api/canvases/{cid}")
    print()
    print("判定:", "全部通过" if not fails else "；".join(fails))
    print("截图: E:/EliaTV-Infinite-Canvas/tools/flow_by_len.png")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())