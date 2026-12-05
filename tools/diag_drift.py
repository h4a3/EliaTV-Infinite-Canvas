"""定位「每次调整节点都会偏一点」的根因。

怀疑链条：
  ① React Flow 的 snapToGrid（snapGrid=GRID_SIZE=16）在 onNodeDragStop 前就把
     落点按 16 取整了 → 微调 5px 会被吃成 0（实测确实每次都是 0）。
  ② 我们的 finalizeDragDrop 又基于「拖动开始时的 init 位置 + 指针位移」重算一次，
     但 init 是拖动**开始**时的快照 → 松手时 RF 已经提交了新位置，
     两套结果打架 → 每次微调都差一点。

验证方式：直接在页面里比对「RF 停在哪」与「finalizeDragDrop 想放哪」。
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"


def make_canvas():
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__drift_diag", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    files = api.get("/api/files").json()
    items = files.get("files") or files.get("items") or []
    fid = None
    for f in items:
        if (f.get("kind") == "image") or str(f.get("mime", "")).startswith("image/"):
            fid = f.get("id")
            break
    if not fid:
        api.delete(f"/api/canvases/{cid}")
        raise SystemExit("!! 没有图片素材")
    nodes = [
        {"id": "mov", "type": "image", "position": {"x": 400, "y": 400},
         "data": {"title": "被拖", "fileId": fid, "width": 580, "height": 320}},
        {"id": "oth", "type": "image", "position": {"x": 1100, "y": 400},
         "data": {"title": "其他", "fileId": fid, "width": 580, "height": 320}},
    ]
    api.put(f"/api/canvases/{cid}/graph", json={"nodes": nodes, "edges": []})
    return cid


# 每次拖动后，同时读「DOM 实际位置」和「后端存的位置」，看是否一致
BOTH = """
() => {
  const vp = document.querySelector('.react-flow__viewport');
  const m = new DOMMatrixReadOnly(getComputedStyle(vp).transform);
  const z = m.a || 1;
  const el = document.querySelector('.react-flow__node[data-id="mov"] .canvas-node');
  const r = el.getBoundingClientRect();
  const rfEl = document.querySelector('.react-flow__node[data-id="mov"]');
  return {
    domLeft: +((r.left - m.e) / z).toFixed(2),
    rfTransform: getComputedStyle(rfEl).transform,
  };
}
"""


def main() -> int:
    cid = make_canvas()
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    print(f"临时画布 {cid}\n")
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/#/c/{cid}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3000)

        z = pg.evaluate("() => { const m = new DOMMatrixReadOnly(getComputedStyle(document.querySelector('.react-flow__viewport')).transform); return m.a }")
        box = pg.evaluate(
            """() => { const el = document.querySelector('.react-flow__node[data-id="mov"] .canvas-node');
                 const r = el.getBoundingClientRect(); return { cx: r.left + r.width/2, cy: r.top + 30 } }"""
        )
        print(f"{'步':>3}{'期望(dom)':>12}{'实际(dom)':>12}{'误差':>8}   后端存储")
        print("-" * 62)
        for i, dpx in enumerate([5, 9, 13, 3, 7, 11], 1):
            before = pg.evaluate(BOTH)["domLeft"]
            pg.mouse.move(box["cx"], box["cy"])
            pg.mouse.down()
            pg.mouse.move(box["cx"] + dpx * z, box["cy"], steps=8)
            pg.wait_for_timeout(140)
            pg.mouse.up()
            pg.wait_for_timeout(450)
            after = pg.evaluate(BOTH)
            api_g = api.get(f"/api/canvases/{cid}/graph").json()
            st = {n["id"]: n["position"]["x"] for n in (api_g.get("nodes") or [])}
            exp = round(before + dpx, 2)
            print(f"{i:>3}{exp:>12}{after['domLeft']:>12}{round(after['domLeft'] - exp, 2):>8}   {st.get('mov')}")
            box = pg.evaluate(
                """() => { const el = document.querySelector('.react-flow__node[data-id="mov"] .canvas-node');
                     const r = el.getBoundingClientRect(); return { cx: r.left + r.width/2, cy: r.top + 30 } }"""
            )
        br.close()
    api.delete(f"/api/canvases/{cid}")
    print()
    print("对照：GRID_SIZE=16，所以 5/9/13/3/7/11 这类小位移理应原样保留（不该被吃掉）")
    return 0


if __name__ == "__main__":
    sys.exit(main())