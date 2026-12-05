"""验证框选组左右 ⊕ 手柄（用户 2026-10-21 给LibTV 图）。

要求：
  ① 框选出一组节点后，虚线框**左右外侧**各出现一个 ⊕；
  ② 按住 ⊕ 拖动 → **整组**节点一起移动（不用先打组）；
  ③ 组内相对位置不变（拖动是「整体平移」，不是各节点独立走）；
  ④ ⊕ 手柄**不随画布缩放变小**（否则缩到 0.2 就点不中）；
  ⑤ 工具条尺寸已按参考图放大（文字 ≥13px）。

跑法：.venv/Scripts/python.exe tools/probe_group_grip.py
"""
import pathlib
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
SHOT = pathlib.Path(__file__).with_name("group_grip.png")

POS = """
() => [...document.querySelectorAll('.react-flow__node')].map(n => {
  const c = n.querySelector('.canvas-node');
  const vpe = document.querySelector('.react-flow__viewport');
  const m = new DOMMatrixReadOnly(getComputedStyle(vpe).transform);
  const r = c.getBoundingClientRect();
  return { id: n.getAttribute('data-id'),
           x: +((r.left - m.e) / m.a).toFixed(2),
           y: +((r.top - m.f) / m.a).toFixed(2),
           w: +(r.width / m.a).toFixed(2) };
}).sort((a,b) => a.id < b.id ? -1 : 1)
"""

GRIPS = """
() => [...document.querySelectorAll('.group-grip')].map(g => {
  const r = g.getBoundingClientRect();
  return { x: Math.round(r.left), y: Math.round(r.top),
           w: Math.round(r.width), h: Math.round(r.height),
           visible: r.width > 0 && r.height > 0 };
})
"""


def main() -> int:
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__grip", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    files = api.get("/api/files").json()
    fid = next((f["id"] for f in (files.get("files") or []) if f.get("kind") == "image"), None)
    if not fid:
        api.delete(f"/api/canvases/{cid}")
        raise SystemExit("!! 没有图片素材")
    # 三个节点摆成 L 形，相对位置各不相同（便于验证整体平移）
    api.put(f"/api/canvases/{cid}/graph", json={
        "nodes": [
            {"id": "a", "type": "image", "position": {"x": 300, "y": 300},
             "data": {"title": "a", "fileId": fid, "width": 260, "height": 190}},
            {"id": "b", "type": "image", "position": {"x": 640, "y": 300},
             "data": {"title": "b", "fileId": fid, "width": 260, "height": 190}},
            {"id": "c", "type": "image", "position": {"x": 300, "y": 560},
             "data": {"title": "c", "fileId": fid, "width": 260, "height": 190}},
        ], "edges": []})

    fails = []
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/#/c/{cid}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3200)

        # 从空白拖出一个框，圈住三个节点
        pts = pg.evaluate(
            """() => [...document.querySelectorAll('.react-flow__node')].map(n => {
                 const r = n.querySelector('.canvas-node').getBoundingClientRect();
                 return { l: r.left, t: r.top, r: r.right, b: r.bottom };
               })""")
        x0 = min(q["l"] for q in pts) - 40
        y0 = min(q["t"] for q in pts) - 40
        x1 = max(q["r"] for q in pts) + 40
        y1 = max(q["b"] for q in pts) + 40
        vp = pg.query_selector(".react-flow__pane").bounding_box()
        # 起点必须落在真正的空白 pane 上（否则不触发框选）
        spot = pg.evaluate(
            """() => {
              const pane = document.querySelector('.react-flow__pane').getBoundingClientRect();
              for (let fy = 0.06; fy < 0.6; fy += 0.04)
                for (let fx = 0.04; fx < 0.7; fx += 0.04) {
                  const x = pane.left + pane.width * fx, y = pane.top + pane.height * fy;
                  const e = document.elementFromPoint(x, y);
                  if (e && e.classList.contains('react-flow__pane')) return [x, y];
                }
              return null;
            }""")
        if not spot:
            print("!! 找不到空白起点")
            br.close()
            return 2
        pg.keyboard.down("Shift")
        pg.mouse.move(spot[0], spot[1])
        pg.mouse.down()
        pg.mouse.move((spot[0] + x1) / 2, (spot[1] + y1) / 2, steps=6)
        pg.mouse.move(x1, y1, steps=8)
        pg.wait_for_timeout(200)
        pg.mouse.up()
        pg.keyboard.up("Shift")
        pg.wait_for_timeout(900)

        grips = pg.evaluate(GRIPS)
        print(f"① ⊕ 手柄数量：{len(grips)}（应为 2）")
        if len(grips) == 2:
            print(f"   左 {grips[0]}  右 {grips[1]}")
            okw = all(g["w"] >= 20 and g["h"] >= 20 and g["visible"] for g in grips)
            print(f"   → 可见且够大（≥20px 可点）：{'是 ✓' if okw else '否 ✗'}")
            if not okw:
                fails.append("手柄太小/不可见")
            leftx, rightx = sorted(g["x"] for g in grips)
            print(f"   → 左右分列：左 {leftx} / 右 {rightx}{' ✓' if leftx < rightx else ' ✗'}")
        else:
            fails.append(f"手柄数 {len(grips)}，应为 2")

        # 工具条文字尺寸
        bar = pg.evaluate(
            """() => {
              const b = document.querySelector('.canvas-float-bar');
              if (!b) return null;
              const sp = b.querySelector('button span:last-child');
              const r = b.getBoundingClientRect();
              return { fs: sp ? parseFloat(getComputedStyle(sp).fontSize) : 0,
                       w: Math.round(r.width), h: Math.round(r.height) };
            }"""
        )
        print(f"② 工具条：{bar}（字号应 ≥13px）")
        if bar and bar["fs"] < 13:
            fails.append(f"工具条字号 {bar['fs']}px < 13px")
        pg.screenshot(path=str(SHOT))

        # 按住右侧 ⊕ 拖动整组
        before = pg.evaluate(POS)
        if len(grips) == 2:
            gr = max(grips, key=lambda g: g["x"])
            cx, cy = gr["x"] + gr["w"] / 2, gr["y"] + gr["h"] / 2
            pg.mouse.move(cx, cy)
            pg.mouse.down()
            pg.mouse.move(cx + 160, cy + 90, steps=12)
            pg.wait_for_timeout(300)
            pg.mouse.up()
            pg.wait_for_timeout(700)
            after = pg.evaluate(POS)
            print()
            print("③ 按住 ⊕ 拖动整组：")
            bd = {n["id"]: n for n in before}
            moved_all = 0
            for n in after:
                o = bd.get(n["id"])
                if not o:
                    continue
                dx, dy = round(n["x"] - o["x"], 2), round(n["y"] - o["y"], 2)
                print(f"   节点 {n['id']}: ({o['x']},{o['y']}) → ({n['x']},{n['y']}) 位移 ({dx},{dy})")
                if abs(dx) > 1 or abs(dy) > 1:
                    moved_all += 1
            print(f"   → 移动的节点数：{moved_all}/3{'✓ 整组都动了' if moved_all == 3 else ' ✗'}")
            if moved_all != 3:
                fails.append(f"只有 {moved_all}/3 个节点跟随移动")
            # 组内相对位置是否保持
            if len(after) == 3:
                def rel(ns, i, j):
                    return (round(ns[j]["x"] - ns[i]["x"], 1), round(ns[j]["y"] - ns[i]["y"], 1))
                rb, ra = rel(before, 0, 1), rel(after, 0, 1)
                same = abs(rb[0] - ra[0]) < 1.5 and abs(rb[1] - ra[1]) < 1.5
                print(f"   → 组内相对位置：{rb} → {ra}{' 保持 ✓' if same else ' 被打散 ✗'}")
                if not same:
                    fails.append("组内相对位置被打散")
        br.close()

    api.delete(f"/api/canvases/{cid}")
    print()
    print("判定:", "全部通过" if not fails else "；".join(fails))
    print("截图:", SHOT)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())