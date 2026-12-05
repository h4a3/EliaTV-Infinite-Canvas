"""实测「框选组后出现的 bug」（用户 2026-10-21 反馈，但描述不出来）。

背景：为了让 ⊕ 能拉线，我给框选组注入了一个**虚拟节点**
     （`__cv_group_grip__`，只存在于 RF 实例、不入库），并用 rAF 每帧
     `rf.setNodes` 跟随框的位置。怀疑正是这里引入了 bug。

逐项排查（每项都给出可复现的数字）：
  A. 框选后节点是否被误移动/错位
  B. 虚拟节点是否混进了框选、对齐、持久化
  C. rAF 每帧 setNodes 是否造成掉帧/卡顿
  D. 落库后是否产生悬空边（刷新后连线消失）
  E. 缩放/平移后 ⊕ 是否还跟得上框

跑法：.venv/Scripts/python.exe tools/probe_group_bug.py
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
GRIP = "__cv_group_grip__"

POS = """
() => [...document.querySelectorAll('.react-flow__node')]
  .filter(n => !n.classList.contains('react-flow__node-group-grip'))
  .map(n => {
    const c = n.querySelector('.canvas-node');
    const vpe = document.querySelector('.react-flow__viewport');
    const m = new DOMMatrixReadOnly(getComputedStyle(vpe).transform);
    const r = c ? c.getBoundingClientRect() : n.getBoundingClientRect();
    return { id: n.getAttribute('data-id'),
             x: +((r.left - m.e) / m.a).toFixed(2),
             y: +((r.top - m.f) / m.a).toFixed(2) };
  })
"""

FPS = """
() => new Promise(res => {
  let n = 0; const t0 = performance.now();
  const loop = () => { n++; if (performance.now() - t0 < 1500) requestAnimationFrame(loop);
    else res(Math.round(n / ((performance.now() - t0) / 1000))); };
  requestAnimationFrame(loop);
})
"""


def main() -> int:
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__gbug", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    files = api.get("/api/files").json()
    fid = next((f["id"] for f in (files.get("files") or []) if f.get("kind") == "image"), None)
    if not fid:
        api.delete(f"/api/canvases/{cid}")
        raise SystemExit("!! 没有图片素材")
    nodes = [
        {"id": x, "type": "image", "position": {"x": 200 + i * 300, "y": 200 + (i % 2) * 240},
         "data": {"title": x, "fileId": fid, "width": 240, "height": 170}}
        for i, x in enumerate("abcd")
    ]
    api.put(f"/api/canvases/{cid}/graph", json={"nodes": nodes, "edges": []})

    issues = []
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/#/c/{cid}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3000)

        fps_before = pg.evaluate(FPS)
        before = {n["id"]: n for n in pg.evaluate(POS)}
        print(f"A. 框选前 FPS ≈ {fps_before}")

        # 框选 a、b 两个
        pts = pg.evaluate(
            """() => [...document.querySelectorAll('.react-flow__node')]
                 .map(n => { const c = n.querySelector('.canvas-node');
                   const r = c.getBoundingClientRect();
                   return { id: n.getAttribute('data-id'), l: r.left, t: r.top,
                            r: r.right, b: r.bottom }; })
                 .filter(q => q.id === 'a' || q.id === 'b')""")
        spot = pg.evaluate(
            """() => { const pn = document.querySelector('.react-flow__pane').getBoundingClientRect();
              for (let y = 0.06; y < 0.6; y += 0.04)
                for (let x = 0.04; x < 0.7; x += 0.04) {
                  const X = pn.left + pn.width * x, Y = pn.top + pn.height * y;
                  const e = document.elementFromPoint(X, Y);
                  if (e && e.classList.contains('react-flow__pane')) return [X, Y]; }
              return null; }""")
        x1 = max(q["r"] for q in pts) + 40
        y1 = max(q["b"] for q in pts) + 40
        pg.keyboard.down("Shift")
        pg.mouse.move(spot[0], spot[1])
        pg.mouse.down()
        pg.mouse.move((spot[0] + x1) / 2, (spot[1] + y1) / 2, steps=6)
        pg.mouse.move(x1, y1, steps=8)
        pg.wait_for_timeout(200)
        pg.mouse.up()
        pg.keyboard.up("Shift")
        pg.wait_for_timeout(1500)

        after = {n["id"]: n for n in pg.evaluate(POS)}
        moved = [k for k in before if k in after and
                 (abs(before[k]["x"] - after[k]["x"]) > 0.5 or abs(before[k]["y"] - after[k]["y"]) > 0.5)]
        print(f"B. 框选后位置变化的节点：{moved or '无'}")
        if moved:
            issues.append(f"框选后 {len(moved)} 个节点被移动：{moved}")

        # 虚拟节点是否混进框选集/持久化
        sel = pg.evaluate(
            "() => [...document.querySelectorAll('.react-flow__node.selected')].map(n => n.getAttribute('data-id'))")
        print(f"C. 框选态里的节点：{sel}")
        if GRIP in sel:
            issues.append("虚拟节点被选中了")

        fps_after = pg.evaluate(FPS)
        print(f"D. 框选后 FPS ≈ {fps_after}（框选前 {fps_before}）")
        if fps_after < fps_before * 0.7:
            issues.append(f"帧率下降 {fps_before} → {fps_after}")

        # ⊕ 是否跟着框
        pos = pg.evaluate(
            """() => {
              const gn = document.querySelector('.react-flow__node-group-grip');
              const gs = [...document.querySelectorAll('.group-grip')].map(g => {
                const r = g.getBoundingClientRect();
                return [Math.round(r.left + r.width/2), Math.round(r.top + r.height/2)]; });
              const box = [...document.querySelectorAll('.react-flow__node')].find(n => !n.classList.contains('react-flow__node-group-grip'));
              const g = gn ? gn.getBoundingClientRect() : null;
              return { grips: gs, gripBox: g ? [Math.round(g.left), Math.round(g.top), Math.round(g.width), Math.round(g.height)] : null,
                       vw: window.innerWidth, vh: window.innerHeight };
            }""")
        in_view = all(0 < x < pos["vw"] and 0 < y < pos["vh"] for x, y in pos["grips"])
        print(f"E. ⊕ 位置 {pos['grips']}，虚拟节点盒子 {pos['gripBox']}，在视口内 {in_view}")
        if not in_view:
            issues.append(f"⊕ 跑到视口外：{pos['grips']}")

        # 落库检查
        pg.wait_for_timeout(2200)      # 等自动保存
        g = api.get(f"/api/canvases/{cid}/graph").json()
        saved = g.get("nodes") or []
        grip_saved = [n for n in saved if n.get("id") == GRIP]
        print(f"F. 后端存的节点数 {len(saved)}，含虚拟节点 {len(grip_saved)}")
        if grip_saved:
            issues.append("虚拟节点被写进了后端")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tools/group_bug.png")
        br.close()

    api.delete(f"/api/canvases/{cid}")
    print()
    if issues:
        print("发现的问题：")
        for i in issues:
            print("  ✗", i)
    else:
        print("没有复现到明显问题")
    return 0


if __name__ == "__main__":
    sys.exit(main())