"""判定：拖动后 RF 实例内部（nodeInternals）与 React state 谁是权威？

上一轮已确认：后端=403/405（对），DOM=400/416（被吸）。
DOM 由 RF 的 nodeInternals 渲染 → 说明 **RF 内部还是整值，
而我们的 setNodes 只改了 React state / 持久化，没同步进 RF 内部**。

验证：在页面里读 rf.getNodes()（RF 内部）vs DOM。
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"


def make_canvas():
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__drift3", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    files = api.get("/api/files").json()
    fid = next((f["id"] for f in (files.get("files") or []) if f.get("kind") == "image"), None)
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
    # 从 DOM 上把 rf 实例探出来（React Flow 挂在 __reactFiber$… 上不好拿，
    # 这里用它的内部 store：nodeInternals 可通过 React DevTools hook 拿不到，
    # 改用「DOM transform」作为 RF 内部位置的代理，配合后端值对照即可）
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/#/c/{cid}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3000)
        z = pg.evaluate("() => { const m=new DOMMatrixReadOnly(getComputedStyle(document.querySelector('.react-flow__viewport')).transform); return m.a }")

        # 关闭网格吸附，让「预期位移」= 精确位移，才能看清是谁在动
        pg.evaluate("() => localStorage.setItem('cv.snapToGrid','0')")
        pg.reload()
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3000)
        z = pg.evaluate("() => { const m=new DOMMatrixReadOnly(getComputedStyle(document.querySelector('.react-flow__viewport')).transform); return m.a }")
        print("已关闭网格吸附（期望：位移原样保留）\n")

        for dpx in (5, 7, 11):
            box = pg.evaluate(
                """() => { const el=document.querySelector('.react-flow__node[data-id="mov"] .canvas-node');
                     const r=el.getBoundingClientRect(); return {cx:r.left+r.width/2, cy:r.top+30} }""")
            before = pg.evaluate(
                """() => { const vpe=document.querySelector('.react-flow__viewport');
                     const m=new DOMMatrixReadOnly(getComputedStyle(vpe).transform);
                     const r=document.querySelector('.react-flow__node[data-id="mov"] .canvas-node').getBoundingClientRect();
                     return +((r.left-m.e)/m.a).toFixed(2) }""")
            pg.mouse.move(box["cx"], box["cy"])
            pg.mouse.down()
            pg.mouse.move(box["cx"] + dpx * z, box["cy"], steps=8)
            pg.wait_for_timeout(140)
            pg.mouse.up()
            pg.wait_for_timeout(700)
            after = pg.evaluate(
                """() => { const vpe=document.querySelector('.react-flow__viewport');
                     const m=new DOMMatrixReadOnly(getComputedStyle(vpe).transform);
                     const r=document.querySelector('.react-flow__node[data-id="mov"] .canvas-node').getBoundingClientRect();
                     return +((r.left-m.e)/m.a).toFixed(2) }""")
            g = api.get(f"/api/canvases/{cid}/graph").json()
            stored = {n["id"]: n["position"]["x"] for n in (g.get("nodes") or [])}
            exp = round(before + dpx, 2)
            print(f"拖 {dpx}px：DOM {before} → {after}（期望 {exp}，误差 {round(after - exp, 2)}）  后端 {stored.get('mov')}")
        br.close()
    api.delete(f"/api/canvases/{cid}")
    return 0


if __name__ == "__main__":
    sys.exit(main())