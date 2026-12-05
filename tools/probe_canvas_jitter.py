"""定位「打开有节点的画布会抖动」的根因。

做法：打开画布后**逐帧采样**每个节点的位置/尺寸，算出「一帧内变化幅度」和
「变化了多少次」。抖动 = 同一个节点在挂载后短时间内被反复写入新位置/新尺寸。
再按时间线打印出来，看抖动集中在哪几 ms（哪个生命周期阶段）。

跑法：.venv/Scripts/python.exe tools/probe_canvas_jitter.py
"""
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "d11ea02b04e9"   # 29 个节点，最能暴露抖动

# 逐帧采样：节点 left/top/width/height（flow 坐标）+ 视口
SAMPLER = """
() => {
  window.__jit = [];
  const t0 = performance.now();
  const loop = () => {
    const vpe = document.querySelector('.react-flow__viewport');
    const m = new DOMMatrixReadOnly(getComputedStyle(vpe).transform);
    const snap = {};
    document.querySelectorAll('.react-flow__node').forEach((n) => {
      const card = n.querySelector('.canvas-node, .group-node');
      if (!card) return;
      const r = card.getBoundingClientRect();
      snap[n.getAttribute('data-id')] = [
        +((r.left - m.e) / m.a).toFixed(2),
        +((r.top - m.f) / m.a).toFixed(2),
        +(r.width / m.a).toFixed(2),
        +(r.height / m.a).toFixed(2),
      ];
    });
    /* ⚠️ 还要量**视口**：用户说的「抖动」很可能是**整张画布在动**
       （fitView / 恢复保存的 viewport / 尺寸回写后再 fitView 反复触发），
       而不是单个节点在动 —— 只量节点会显示「没有抖动」而漏掉真凶。 */
    const vpBox = document.querySelector('.canvas-node') || document.body;
    const vr = vpBox.getBoundingClientRect();
    window.__jit.push([Math.round(performance.now() - t0), snap,
      [+m.a.toFixed(4), +m.e.toFixed(2), +m.f.toFixed(2),
       +vr.left.toFixed(2), +vr.top.toFixed(2), +vr.width.toFixed(2)]]);
    if (performance.now() - t0 < 4000) requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
  return 'started';
}
"""


def main() -> int:
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        # ⚠️ 抖动发生在「打开」的那一瞬间（挂载 → 量尺寸 → 写回 → 图片加载 → 再量…），
        #    等页面稳定再采样会完全错过（实测稳定态 242 帧 0 变化）。
        #    做法：先 goto 到**首页**（让 JS bundle 加载完），再用 hash 路由切进目标画布，
        #    这样能在 hash 切换**之前**就把采样器挂上，覆盖整个挂载过程。
        pg.goto(f"{BASE}/")
        pg.wait_for_timeout(3000)
        pg.evaluate(SAMPLER)          # 启动采样（rAF 循环）
        pg.evaluate(f"() => {{ location.hash = '#/c/{CANVAS}?t={int(time.time() * 1000)}' }}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(4300)
        frames = pg.evaluate("() => { const d = window.__jit || []; window.__jit = null; return d }")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tools/jitter.png")
        br.close()

    if len(frames) < 10:
        print("!! 采样帧数不足")
        return 2

    print(f"共采样 {len(frames)} 帧")

    # ── 先看**视口**（整张画布在不在动）—— 这才是「抖动」最常见的真凶 ──
    print("\n【视口轨迹】(zoom, x, y)")
    vp_changes = []
    for i in range(1, len(frames)):
        a, b = frames[i - 1][2], frames[i][2]
        d = max(abs(b[0] - a[0]), abs(b[1] - a[1]), abs(b[2] - a[2]))
        if d > 0.01:
            vp_changes.append((frames[i][0], a, b, d))
    print(f"  视口变化 {len(vp_changes)} 帧")
    for t, a, b, d in vp_changes[:14]:
        print(f"  t={t:>5}ms  zoom {a[0]}→{b[0]}  x {a[1]}→{b[1]}  y {a[2]}→{b[2]}  (Δ{d:.2f})")
    if len(vp_changes) > 14:
        print(f"  … 共 {len(vp_changes)} 帧")

    # ── 再看节点（单节点在不在动）──
    changed_frames = []
    for i in range(1, len(frames)):
        _, a, _ = frames[i - 1]
        _, b, _ = frames[i]
        diffs = []
        for k in b:
            if k in a:
                d = max(abs(b[k][j] - a[k][j]) for j in range(4))
                if d > 0.5:
                    diffs.append((k, d))
        if diffs:
            changed_frames.append((frames[i][0], diffs))

    print(f"发生变化的帧：{len(changed_frames)} / {len(frames)}")
    if not changed_frames:
        print("→ 没有抖动")
        return 0

    print("\n时间线（每帧变化的节点数 / 最大变化量 px）：")
    for t, diffs in changed_frames[:20]:
        mx = max(d for _, d in diffs)
        print(f"  t={t:>5}ms  节点数 {len(diffs):>3}  最大变化 {mx:>8.2f}px")

    # 哪些节点抖得最凶
    from collections import defaultdict
    per = defaultdict(lambda: [0, 0.0])
    for _, diffs in changed_frames:
        for k, d in diffs:
            per[k][0] += 1
            per[k][1] = max(per[k][1], d)
    print("\n抖动最多的节点：")
    for k, (cnt, mx) in sorted(per.items(), key=lambda x: -x[1][0])[:8]:
        print(f"  {k}: 变化 {cnt} 次，最大 {mx:.2f}px")

    # 区分是位置抖还是尺寸抖
    pos_cnt = size_cnt = 0
    for i in range(1, len(frames)):
        a, b = frames[i - 1][1], frames[i][1]
        for k in b:
            if k not in a:
                continue
            if max(abs(b[k][0] - a[k][0]), abs(b[k][1] - a[k][1])) > 0.5:
                pos_cnt += 1
            if max(abs(b[k][2] - a[k][2]), abs(b[k][3] - a[k][3])) > 0.5:
                size_cnt += 1
    print(f"\n位置变化 {pos_cnt} 次 / 尺寸变化 {size_cnt} 次")
    print("截图: E:/EliaTV-Infinite-Canvas/tools/jitter.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())