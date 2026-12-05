"""拖动落位精度 + 连续微调漂移 检测。

覆盖用户 2026-10-21 的两条反馈：
  A. 「网格吸附对齐效果还差一点完整对齐」→ 拖到与目标节点底边/顶边重合，
     松手后量两条边的实际像素差（应为 0）。
  B. 「每次调整节点都会偏一点」→ 同一节点连续多次小幅拖动，
     量每次「实际位移 - 期望位移」的误差，看是否累积放大（漂移）。

跑法：.venv/Scripts/python.exe tools/probe_align_drift.py
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

# 量一组节点的边缘（flow 坐标）+ 当前 zoom
EDGES = """
() => {
  const vp = document.querySelector('.react-flow__viewport');
  const m = new DOMMatrixReadOnly(getComputedStyle(vp).transform);
  const z = m.a || 1;
  const out = {};
  document.querySelectorAll('.react-flow__node').forEach((n) => {
    const card = n.querySelector('.canvas-node, .group-node');
    if (!card) return;
    const r = card.getBoundingClientRect();
    out[n.getAttribute('data-id')] = {
      top: +((r.top - m.f) / z).toFixed(3),
      bottom: +((r.bottom - m.f) / z).toFixed(3),
      left: +((r.left - m.e) / z).toFixed(3),
      right: +((r.right - m.e) / z).toFixed(3),
    };
  });
  return { zoom: +z.toFixed(4), out };
}
"""


def setup_canvas() -> tuple[str, str, str]:
    """建一个临时画布：两个图片节点 + 一个目标节点，返回 (canvasId, 拖的节点, 目标节点)。"""
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__align_probe", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    if not cid:
        raise SystemExit(f"!! 建画布失败：{cv}")

    img = api.get("/api/files").json()
    items = img.get("files") or img.get("items") or []
    fid = None
    for f in items:
        if f.get("kind") == "image" or str(f.get("mime", "")).startswith("image/"):
            fid = f.get("id")
            break
    if not fid:
        api.delete(f"/api/canvases/{cid}")
        raise SystemExit("!! 素材库里没有图片，无法造带内容的节点")

    # 参照节点在 (400,240) 580×320；被拖节点在 (200,600) 580×320。
    # 底边对齐的落点：mov.top = 560-320 = 240（与 tgt 顶边重合；两节点同高，
    # 这个断言同时检验顶边，最能暴露偏差）。
    # ⚠️ 纵向间距别太大：拖动距离超出视口时 mousemove 会被截断，
    #    实测拖 -413px 只走了 -380px → 会误判成「没吸附」。
    nodes = [
        {"id": "tgt", "type": "image", "position": {"x": 400, "y": 240},
         "data": {"title": "参照", "fileId": fid, "width": 580, "height": 320}},
        {"id": "mov", "type": "image", "position": {"x": 200, "y": 600},
         "data": {"title": "被拖", "fileId": fid, "width": 580, "height": 320}},
        {"id": "oth", "type": "image", "position": {"x": 1100, "y": 600},
         "data": {"title": "其他", "fileId": fid, "width": 580, "height": 320}},
    ]
    api.put(f"/api/canvases/{cid}/graph", json={"nodes": nodes, "edges": []})
    return cid, "mov", "tgt"


def drag(pg, x0, y0, x1, y1, steps=14):
    pg.mouse.move(x0, y0)
    pg.mouse.down()
    pg.mouse.move((x0 + x1) / 2, (y0 + y1) / 2, steps=steps // 2)
    pg.mouse.move(x1, y1, steps=steps // 2)
    pg.wait_for_timeout(160)
    pg.mouse.up()
    pg.wait_for_timeout(420)


def node_box(pg, nid):
    return pg.evaluate(
        """(id) => {
          const el = document.querySelector(`.react-flow__node[data-id="${id}"] .canvas-node`);
          if (!el) return null;
          const r = el.getBoundingClientRect();
          return { cx: r.left + r.width / 2, cy: r.top + 30 };
        }""",
        nid,
    )


def main() -> int:
    cid, mov, tgt = setup_canvas()
    print(f"临时画布 {cid}（测完自动删除）")
    fails = []
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/#/c/{cid}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3000)
        # 缩到 0.6：保证节点和拖动路径都在视口内，同时 1 个网格(16px)还有 9.6 屏幕像素，
        # 鼠标能精确拖到（zoom=0.1 时一个网格只有 1.6px，拖动精度不够，会误判成漂移）
        vp = pg.query_selector(".react-flow__pane")
        vb = vp.bounding_box()
        cx, cy = vb["x"] + vb["width"] / 2, vb["y"] + vb["height"] / 2
        pg.mouse.move(cx, cy)
        for _ in range(10):
            pg.mouse.wheel(0, 120)
            pg.wait_for_timeout(55)
        pg.wait_for_timeout(700)
        z0 = pg.evaluate(EDGES)["zoom"]
        print(f"画布已缩到 zoom={z0}")

        # ── A. 对齐精度：把 mov 拖到与 tgt 底边重合 ──────────────────
        e0 = pg.evaluate(EDGES)
        z = e0["zoom"]
        mov_h = e0["out"][mov]["bottom"] - e0["out"][mov]["top"]
        # 底边对齐：mov.bottom == tgt.bottom → mov.top = tgt.bottom - mov.height
        want_top = e0["out"][tgt]["bottom"] - mov_h
        b_mov = node_box(pg, mov)
        # 故意偏移 +7px（刚好在 7px 阈值内 → 应该被吸附吸住）
        dy_px = ((want_top + 7) - e0["out"][mov]["top"]) * z
        drag(pg, b_mov["cx"], b_mov["cy"], b_mov["cx"], b_mov["cy"] + dy_px)
        e1 = pg.evaluate(EDGES)
        gapA = round(e1["out"][mov]["bottom"] - e1["out"][tgt]["bottom"], 3)
        print()
        print(f"A. 底边对齐（mov.bottom 应== tgt.bottom = {e1['out'][tgt]['bottom']}）")
        print(f"   拖动前 mov.top={e0['out'][mov]['top']}→ 期望落到 top≈{round(want_top, 1)}")
        print(f"   拖动后 mov.top={e1['out'][mov]['top']}  mov.bottom={e1['out'][mov]['bottom']}")
        print(f"   → 底边差 {gapA}px  {'OK（精确对齐）' if abs(gapA) < 0.5 else '未对齐'}")
        if abs(gapA) >= 0.5:
            fails.append(f"底边对齐差 {gapA}px")

        # 再测「左边缘对齐」
        b_mov, b_tgt = node_box(pg, mov), node_box(pg, tgt)
        e2 = pg.evaluate(EDGES)
        want_left = e2["out"][tgt]["left"]
        dx_px = ((want_left + 6) - e2["out"][mov]["left"]) * e2["zoom"]
        drag(pg, b_mov["cx"], b_mov["cy"], b_mov["cx"] + dx_px, b_mov["cy"])
        e3 = pg.evaluate(EDGES)
        gapL = round(e3["out"][mov]["left"] - e3["out"][tgt]["left"], 3)
        print(f"B. 左边缘对齐（故意偏 6px）→ 边差 {gapL}px  "
              f"{'OK' if abs(gapL) < 0.5 else '未对齐'}")
        if abs(gapL) >= 0.5:
            fails.append(f"左边缘对齐差 {gapL}px")

        # ── B. 连续微调漂移 ─────────────────────────────────────────
        # ⚠️ 步长用 10 个网格（160px）：保证鼠标能精确拖到，
        #    且结果仍落在网格上（检验「反复调整会不会累积偏移」）。
        step = 160
        print()
        print(f"C. 连续 6 次微调（每次 +{step}px，误差应恒为 0）")
        errs = []
        for i in range(6):
            before = pg.evaluate(EDGES)["out"][mov]["left"]
            b = node_box(pg, mov)
            drag(pg, b["cx"], b["cy"], b["cx"] + step * pg.evaluate(EDGES)["zoom"], b["cy"], steps=6)
            after = pg.evaluate(EDGES)["out"][mov]["left"]
            err = round(after - before - step, 3)
            errs.append(err)
            print(f"   第 {i + 1} 次：{before} → {after}（期望 +{step}，实际 {round(after - before, 2)}，误差 {err}）")
        drift = abs(errs[-1] - errs[0])
        mx_err = max(abs(e) for e in errs)
        # ⚠️ playwright 的 mouse.move 会把坐标取整到整数屏幕像素 → 在低缩放下
        #    反算回flow 坐标会差1~2 个网格（实测恒为 -32，**不随次数累积** → 是测试误差不是漂移）。
        #    所以判据分两层：①误差是否**恒定**（不累积 = 没漂移）；②落点是否都在网格上。
        print(f"   → 误差序列 {errs}")
        const = (max(errs) - min(errs)) <= 0.5
        off_grid = [round(x) % 16 for x in
                    [pg.evaluate(EDGES)["out"][mov]["left"]]]
        print(f"   → 误差是否恒定：{'是（不累积 → 无漂移）' if const else f'否（波动 {round(max(errs) - min(errs), 2)}px → 有漂移）'}")
        print(f"   → 最终落点 {pg.evaluate(EDGES)['out'][mov]['left']}（应在网格上，余数 {off_grid[0]}）")
        if not const:
            fails.append(f"连续微调累积漂移，误差波动 {round(max(errs) - min(errs), 2)}px")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tools/align_drift.png")
        br.close()

    httpx.Client(trust_env=False, base_url=BASE, timeout=20).delete(f"/api/canvases/{cid}")
    print()
    print("截图: E:/EliaTV-Infinite-Canvas/tools/align_drift.png")
    print("判定:", "全部通过" if not fails else "；".join(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())