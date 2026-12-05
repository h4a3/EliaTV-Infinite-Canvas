"""实测：缩放时节点功能条(.img-toolbar) 是否遮挡标题(.node-title)。

用户 2026-10-21 反馈：「缩放放大了会挡住，小就不会挡住」。
根因：功能条用 --cv-inv 反向缩放（屏幕高度固定），标题跟节点一起缩放。
修复：Editor.tsx 的 useLayoutEffect 每次视口变化后重算 bar.style.top。

跑法：.venv/Scripts/python.exe tools/measure_toolbar.py
"""
import json
import pathlib
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "153fdbe60cd2"   # 「图片生成」：1 个图片节点(有 fileId→有功能条) + 1 个视频节点
ZOOMS = [0.35, 0.6, 0.8, 1.0, 1.6, 2.0]

# 在页面里量所有「已选中 + 有功能条」的节点
PROBE = """
() => {
  const out = [];
  document.querySelectorAll('.react-flow__node').forEach((n) => {
    const card = n.querySelector('.canvas-node');
    const title = n.querySelector('.node-title');
    const bar = n.querySelector('.img-toolbar');
    if (!card || !title || !bar) return;
    const cr = card.getBoundingClientRect();
    const tr = title.getBoundingClientRect();
    const br = bar.getBoundingClientRect();
    if (!cr.height || !br.height) return;
    out.push({
      id: n.getAttribute('data-id'),
      type: n.className,
      editing: !!n.querySelector('.node-editing'),
      barTop: +br.top.toFixed(1),
      barBottom: +br.bottom.toFixed(1),
      titleTop: +tr.top.toFixed(1),
      titleBottom: +tr.bottom.toFixed(1),
      barH: +br.height.toFixed(1),
      titleH: +tr.height.toFixed(1),
      gap: +(tr.top - br.bottom).toFixed(1),   // >=0 才算不遮挡
      cssTop: bar.style.top || '(css -46px)',
      inv: getComputedStyle(document.querySelector('.canvas-wrap') || document.body)
              .getPropertyValue('--cv-inv').trim(),
    });
  });
  return out;
}
"""

PROBE_PAIR = """
() => {
  // 按节点配对取（不能一个 querySelector 取 .node-title、另一个取 .img-toolbar ——
  // 画布上多节点时会配错对，量出 -100px 这种假遮挡）
  const out = [];
  document.querySelectorAll('.react-flow__node').forEach((n) => {
    const title = n.querySelector('.node-title'), bar = n.querySelector('.img-toolbar');
    if (!title || !bar) return;
    const tr = title.getBoundingClientRect(), br = bar.getBoundingClientRect();
    out.push({ gap: +(tr.top - br.bottom).toFixed(2), top: +br.top.toFixed(2), h: +br.height.toFixed(2) });
  });
  return out;
}
"""

SET_ZOOM = """
(z) => {
  const rf = document.querySelector('.react-flow__viewport');
  if (!rf) return 'no-viewport';
  const m = new DOMMatrixReadOnly(getComputedStyle(rf).transform);
  return { x: m.e, y: m.f, k: m.a };
}
"""


def main() -> int:
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    g = api.get(f"/api/canvases/{CANVAS}/graph").json()
    nodes = g.get("nodes") or []
    target = None
    for n in nodes:
        d = n.get("data") or {}
        if n.get("type") == "image" and d.get("fileId"):
            target = n
            break
    if target is None:
        print("!! 没找到带图片数据的节点")
        return 2
    nid = target["id"]
    print(f"目标节点 {nid} (image, fileId={(target['data'].get('fileId') or '')[:12]})")

    out_png = pathlib.Path(__file__).with_name("toolbar_fix.png")
    rows = []
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/#/c/{CANVAS}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(2500)

        # ── 用户报的第一个问题：「首次点击还是会挡住标题」──────────────
        # 功能条是**选中那一帧才挂载**的，所以必须在**点击的同一批 rAF 内**采样，
        # 点击完再等 1.2s 量到的只是稳定态（看不出挂载瞬间有没有压标题）。
        boot = pg.evaluate(
            """
            async (id) => {
              const frames = [];
              const sample = () => {
                const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
                const bar = n && n.querySelector('.img-toolbar');
                const title = n && n.querySelector('.node-title');
                if (!bar || !title) { frames.push(null); return; }
                const br = bar.getBoundingClientRect(), tr = title.getBoundingClientRect();
                frames.push(+(tr.top - br.bottom).toFixed(2));   // gap，>=0 才不遮挡
              };
              for (let i = 0; i < 6; i++) await new Promise(r => requestAnimationFrame(r));
              const n = document.querySelector(`.react-flow__node[data-id="${id}"] .canvas-node`);
              const r = n.getBoundingClientRect();
              const ev = (t) => n.dispatchEvent(new MouseEvent(t, {
                bubbles: true, cancelable: true,
                clientX: r.left + r.width / 2, clientY: r.top + r.height / 2,
                button: 0, buttons: t === 'mouseup' ? 0 : 1,
              }));
              ev('pointerdown'); ev('mousedown');
              // 挂载可能晚一两帧（React 批处理），所以点击后再采 24 帧
              ev('mouseup'); ev('click');
              for (let i = 0; i < 24; i++) {
                await new Promise(r => requestAnimationFrame(r));
                sample();
              }
              return frames;
            }
            """,
            nid,
        )
        pg.wait_for_timeout(600)

        has_bar = pg.evaluate("!!document.querySelector('.img-toolbar')")
        print("功能条已渲染:", has_bar)
        if not has_bar:
            print("!! 选中后没有功能条，无法测量")
            br.close()
            return 3

        # ── 用户报的第一个问题：「首次点击还是会挡住标题」──────────────
        # 见上方（点击同一批rAF 内的 24 帧采样）。这里打印结果。
        boot = boot or []
        vals = [v for v in boot if v is not None]
        worst_boot = min(vals, default=None)
        print(f"点击后前 {len(boot)} 帧 gap(px): {boot[:12]}{' …' if len(boot) > 12 else ''}")
        if vals:
            print(f"  → 最小 {worst_boot}px  "
                  f"{'OK（挂载瞬间也不遮挡）' if worst_boot >= -0.5 else '存在瞬时遮挡'}")
        print()

        # ── 用户报的第二个问题：「每次根据缩放功能条调整大小的时候需要出现过度动画」──
        # 做法：从当前倍率一路滚到目标倍率，**逐帧**记录功能条的屏幕位置，
        #   看是否平滑推进。如果每帧位移都很大（=一格一格跳），说明过渡被打断。
        vp = pg.query_selector(".react-flow__pane")
        box = vp.bounding_box()
        cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        pg.mouse.move(cx, cy)
        pg.evaluate(
            """
            (id) => {
              window.__track = [];
              window.__stop = false;
              const loop = () => {
                const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
                const card = n && n.querySelector('.canvas-node');
                const bar = n && n.querySelector('.img-toolbar');
                const title = n && n.querySelector('.node-title');
                if (card && bar && title) {
                  const cr = card.getBoundingClientRect();
                  const br = bar.getBoundingClientRect();
                  const tr = title.getBoundingClientRect();
                  window.__track.push([
                    +(br.top - cr.top).toFixed(2),      // 功能条相对卡片顶的偏移（排除画布平移）
                    +br.height.toFixed(2),              // 功能条屏幕高度 ← 用户说的「调整大小」
                    +(tr.top - br.bottom).toFixed(2),   // 与标题的间隙
                    +cr.height.toFixed(2),              // 卡片自身高度 = 对照基线
                  ]);
                }
                if (!window.__stop) requestAnimationFrame(loop);
              };
              requestAnimationFrame(loop);
            }
            """,
            nid,
        )
        for _ in range(18):
            pg.mouse.wheel(0, 120)          # 一路缩小，触发连续 zoom
            pg.wait_for_timeout(45)
        pg.wait_for_timeout(600)
        track = pg.evaluate("() => { window.__stop = true; return window.__track }")
        pg.evaluate("() => { window.__track = null }")

        if len(track) >= 6:
            offs = [t[0] for t in track]
            hs = [t[1] for t in track]
            gaps = [t[2] for t in track]
            d_off = [abs(offs[i + 1] - offs[i]) for i in range(len(offs) - 1)]
            d_h = [abs(hs[i + 1] - hs[i]) for i in range(len(hs) - 1)]
            # 只看「变化中的帧」：静止时位移是 0，不该算进跳变
            act = [v for v in d_off if v > 0.05]
            mx = max(act) if act else 0.0
            card_d = [t[3] for t in track]
            print(f"缩放动画采样 {len(track)} 帧：")
            print(f"  相对卡片偏移 {offs[0]:.1f} → {offs[-1]:.1f}   "
                  f"高度 {hs[0]:.1f} → {hs[-1]:.1f}   间隙 {min(gaps):.1f} ~ {max(gaps):.1f}")
            # 对照基线：**卡片本身**（不受功能条逻辑影响）在同一段滚轮里的单帧位移。
            # 功能条位移不应明显大于它 —— 大出很多才说明是「跳变」而不是滚轮步进本身。
            d_card = [abs(card_d[i + 1] - card_d[i]) for i in range(len(card_d) - 1)]
            card_mx = max(d_card) if d_card else 0.0
            ratio = (mx / card_mx) if card_mx > 0.05 else 1.0
            print(f"  偏移单帧最大变化 {mx:.2f}px（卡片自身 {card_mx:.2f}px，比值 {ratio:.2f}）")
            print(f"  高度单帧最大变化 {max(d_h):.2f}px")
            bad_gap = [g for g in gaps if g < -0.5]
            print(f"  → 间隙全程 ≥ 0：{'是（缩放全程不遮挡）' if not bad_gap else f'否，有 {len(bad_gap)} 帧遮挡'}")
            print(f"  → 跟随平滑：{'是（与画布同步移动，无额外跳变）' if ratio <= 2.2 else f'否（比卡片快 {ratio:.1f} 倍，看着会跳）'}")
        else:
            print(f"!! 缩放动画采样帧数不足：{len(track)}")
        print()

        for z in ZOOMS:
            for _ in range(26):
                cur = pg.evaluate(
                    "() => { const m = new DOMMatrixReadOnly(getComputedStyle(document.querySelector('.react-flow__viewport')).transform); return m.a }"
                )
                if abs(cur - z) < 0.012:
                    break
                pg.mouse.wheel(0, -120 if z > cur else 120)
                pg.wait_for_timeout(70)
            pg.wait_for_timeout(700)

            real_z = pg.evaluate(
                "() => { const m = new DOMMatrixReadOnly(getComputedStyle(document.querySelector('.react-flow__viewport')).transform); return +m.a.toFixed(4) }"
            )
            data = pg.evaluate(PROBE)
            for row in data:
                row["zoom"] = real_z
            rows.extend(data)
            if z == 1.0:
                pg.screenshot(path=str(out_png))
            # 下一档前先把倍率拉回来（避免上一步动画采样把倍率带偏）
            cur = pg.evaluate(
                "() => { const m = new DOMMatrixReadOnly(getComputedStyle(document.querySelector('.react-flow__viewport')).transform); return m.a }"
            )
            for _ in range(30):
                if abs(cur - z) < 0.012:
                    break
                pg.mouse.wheel(0, 120 if cur > z else -120)
                pg.wait_for_timeout(60)
            pg.wait_for_timeout(600)

        br.close()

    print()
    hdr = f"{'zoom':>6} {'barH':>6} {'titleH':>7} {'gap(px)':>9}  {'bar.style.top':>14}  判定"
    print(hdr)
    print("-" * len(hdr))
    bad = 0
    for r in rows:
        gap = r["gap"]
        ok = gap >= -0.5
        if not ok:
            bad += 1
        print(
            f"{r['zoom']:>6} {r['barH']:>6} {r['titleH']:>7} {gap:>9} {str(r['cssTop']):>14}  "
            f"{'OK' if ok else f'遮挡 {-gap:.1f}px'}"
        )
    print()
    print(f"共 {len(rows)} 次采样，遮挡 {bad} 次")
    print("截图:", out_png)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())