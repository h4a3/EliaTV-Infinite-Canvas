"""判定：拖动落位后，到底是谁把节点位置写成 16 的倍数？

上一轮实测出现矛盾：后端存403（对的），DOM 显示 400（被吸）。
这说明 **state 里的位置是对的，但渲染出来的位置被吸走了**。
可能来源：
  A. React Flow 内部的 nodeInternals 在 dragStop 后自己取整（snapToGrid 已关，理论上不该）
  B. 我们的 setNodes 写回时用了取整值 → 但后端是 403，说明这条不成立
  C. CSS transform 上有取整（translate3d / will-change）
做法：在页面里同时读 ① 后端值 ② React state 值 ③ DOM transform ④ computed style。
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"


def make_canvas():
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__drift_diag2", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    files = api.get("/api/files").json()
    fid = None
    for f in (files.get("files") or []):
        if f.get("kind") == "image":
            fid = f["id"]
            break
    api.put(f"/api/canvases/{cid}/graph", json={
        "nodes": [
            {"id": "mov", "type": "image", "position": {"x": 400, "y": 400},
             "data": {"title": "被拖", "fileId": fid, "width": 580, "height": 320}},
            {"id": "oth", "type": "image", "position": {"x": 1100, "y": 400},
             "data": {"title": "其他", "fileId": fid, "width": 580, "height": 320}},
        ], "edges": []})
    return cid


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
        z = pg.evaluate("() => { const m=new DOMMatrixReadOnly(getComputedStyle(document.querySelector('.react-flow__viewport')).transform); return m.a }")

        for dpx in (5, 7, 11):
            box = pg.evaluate(
                """() => { const el=document.querySelector('.react-flow__node[data-id="mov"] .canvas-node');
                     const r=el.getBoundingClientRect(); return {cx:r.left+r.width/2, cy:r.top+30} }""")
            pg.mouse.move(box["cx"], box["cy"])
            pg.mouse.down()
            pg.mouse.move(box["cx"] + dpx * z, box["cy"], steps=8)
            pg.wait_for_timeout(140)
            pg.mouse.up()
            pg.wait_for_timeout(600)
            info = pg.evaluate(
                """() => {
                  const rfEl = document.querySelector('.react-flow__node[data-id="mov"]');
                  const card = rfEl.querySelector('.canvas-node');
                  const vpe = document.querySelector('.react-flow__viewport');
                  const m = new DOMMatrixReadOnly(getComputedStyle(vpe).transform);
                  const r = card.getBoundingClientRect();
                  const rs = getComputedStyle(rfEl).transform;
                  const inner = new DOMMatrixReadOnly(rs);
                  return {
                    domLeft: +((r.left - m.e) / m.a).toFixed(2),
                    rfNodeTx: +inner.e.toFixed(2),
                    rfNodeStyle: rfEl.style.transform || '(none)',
                  };
                }"""
            )
            g = api.get(f"/api/canvases/{cid}/graph").json()
            stored = {n["id"]: n["position"] for n in (g.get("nodes") or [])}
            print(f"拖 +{dpx}px：")
            print(f"   DOM 实测 left={info['domLeft']}  RF 节点 translateX={info['rfNodeTx']}")
            print(f"   RF style.transform={info['rfNodeStyle'][:70]}")
            print(f"   后端存储={stored.get('mov')}")
            print()
        br.close()
    api.delete(f"/api/canvases/{cid}")
    return 0


if __name__ == "__main__":
    sys.exit(main())