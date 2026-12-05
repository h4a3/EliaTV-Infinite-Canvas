"""诊断「网格吸附丢失」（用户 2026-10-21）。

背景：为了让对齐精确，我把 React Flow 的 snapToGrid 关掉，改由 finalizeDragDrop
     单点负责网格吸附。但 finalizeDragDrop 开头有两处提前 return：
        if (!aligned || !init.size) return
        if (!anchor) return
     一旦对齐上下文缺失（beginAlign 没跑/ aligned 为 null），
     **网格吸附也一起没了** → 节点落在任意小数位置。

验证：拖一个节点走一段非网格距离，看落点是否落在 16 的倍数上。
     网格吸附开着→ 落点是 16 的倍数；丢了 → 落点是任意小数。

跑法：.venv/Scripts/python.exe tools/probe_grid_snap.py
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

POS = """
() => {
  const vpe = document.querySelector('.react-flow__viewport');
  const m = new DOMMatrixReadOnly(getComputedStyle(vpe).transform);
  const el = document.querySelector('.react-flow__node[data-id="mov"] .canvas-node');
  const r = el.getBoundingClientRect();
  return { left: +((r.left - m.e) / m.a).toFixed(2), zoom: +m.a.toFixed(4) };
}
"""


def main() -> int:
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__gridsnap", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    files = api.get("/api/files").json()
    fid = next((f["id"] for f in (files.get("files") or []) if f.get("kind") == "image"), None)
    if not fid:
        api.delete(f"/api/canvases/{cid}")
        raise SystemExit("!! 没有图片素材")
    api.put(f"/api/canvases/{cid}/graph", json={
        "nodes": [
            {"id": "mov", "type": "image", "position": {"x": 400, "y": 400},
             "data": {"title": "被拖", "fileId": fid, "width": 300, "height": 220}},
            {"id": "oth", "type": "image", "position": {"x": 1300, "y": 900},
             "data": {"title": "其他", "fileId": fid, "width": 300, "height": 220}},
        ], "edges": []})

    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/#/c/{cid}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3000)

        sw = pg.evaluate("() => localStorage.getItem('cv.snapToGrid')")
        print(f"localStorage.cv.snapToGrid = {sw!r}（null=未设置→默认开）")

        results = []
        # 故意拖**非网格**距离：+37px（不是 16 的倍数）
        for dpx in (37, 53, 29):
            box = pg.evaluate(
                """() => { const el=document.querySelector('.react-flow__node[data-id="mov"] .canvas-node');
                     const r=el.getBoundingClientRect(); return {cx:r.left+r.width/2, cy:r.top+24} }""")
            before = pg.evaluate(POS)
            pg.mouse.move(box["cx"], box["cy"])
            pg.mouse.down()
            pg.mouse.move(box["cx"] + dpx * before["zoom"], box["cy"], steps=8)
            pg.wait_for_timeout(150)
            pg.mouse.up()
            pg.wait_for_timeout(500)
            after = pg.evaluate(POS)
            moved = round(after["left"] - before["left"], 2)
            rem = round(after["left"] % 16, 2)
            on_grid = abs(rem) < 0.01 or abs(rem - 16) < 0.01
            results.append((dpx, before["left"], after["left"], moved, rem, on_grid))
            print(f"拖 {dpx}px：{before['left']} → {after['left']}"
                  f"（实际位移 {moved}，落点%16 = {rem}）{'✓ 在网格上' if on_grid else '✗ 掉出网格'}")

        ok = all(r[5] for r in results)

        # ── 场景2：**拖动过程中**是否实时吸附（松手前就该看到）──
        print()
        print("场景 2：拖动过程中（按住不放）落点是否已吸附")
        box = pg.evaluate(
            """() => { const el=document.querySelector('.react-flow__node[data-id="mov"] .canvas-node');
                 const r=el.getBoundingClientRect(); return {cx:r.left+r.width/2, cy:r.top+24} }""")
        before = pg.evaluate(POS)
        pg.mouse.move(box["cx"], box["cy"])
        pg.mouse.down()
        pg.mouse.move(box["cx"] + 37 * before["zoom"], box["cy"], steps=8)
        pg.wait_for_timeout(400)
        mid = pg.evaluate(POS)
        rem_mid = round(mid["left"] % 16, 2)
        on_grid_mid = abs(rem_mid) < 0.01 or abs(rem_mid - 16) < 0.01
        print(f"  拖动中：{before['left']} → {mid['left']}，%16 = {rem_mid}"
              f"  {'✓ 实时吸附' if on_grid_mid else '✗ 拖动中没有吸附（松手才吸）'}")
        pg.mouse.up()
        pg.wait_for_timeout(400)
        pg.mouse.move(box["cx"] + 37, box["cy"])
        # 复位
        api.put(f"/api/canvases/{cid}/graph", json={
            "nodes": [
                {"id": "mov", "type": "image", "position": {"x": 400, "y": 400},
                 "data": {"title": "被拖", "fileId": fid, "width": 300, "height": 220}},
                {"id": "oth", "type": "image", "position": {"x": 1300, "y": 900},
                 "data": {"title": "其他", "fileId": fid, "width": 300, "height": 220}},
            ], "edges": []})
        pg.wait_for_timeout(900)

        # ── 场景3：**多选**一起拖动 ────────────────────────────────
        print()
        print("场景 3：多选（两个节点）一起拖动")
        pg.evaluate(
            """() => {
              const ns = [...document.querySelectorAll('.react-flow__node .canvas-node')];
              ns.forEach(n => {
                const r = n.getBoundingClientRect();
                const ev = (t) => n.dispatchEvent(new MouseEvent(t, {
                  bubbles: true, cancelable: true,
                  clientX: r.left + r.width/2, clientY: r.top + 24,
                  button: 0, buttons: t === 'mouseup' ? 0 : 1 }));
                ev('pointerdown'); ev('mousedown'); ev('mouseup'); ev('click');
              });
            }"""
        )
        pg.wait_for_timeout(500)
        pg.keyboard.down("Shift")
        pg.evaluate(
            """() => {
              const ns = [...document.querySelectorAll('.react-flow__node .canvas-node')];
              ns.forEach(n => {
                const r = n.getBoundingClientRect();
                const ev = (t) => n.dispatchEvent(new MouseEvent(t, {
                  bubbles: true, cancelable: true, shiftKey: true,
                  clientX: r.left + r.width/2, clientY: r.top + 24,
                  button: 0, buttons: t === 'mouseup' ? 0 : 1 }));
                ev('pointerdown'); ev('mousedown'); ev('mouseup'); ev('click');
              });
            }"""
        )
        pg.keyboard.up("Shift")
        pg.wait_for_timeout(600)
        sel_n = pg.evaluate("() => document.querySelectorAll('.react-flow__node.selected').length")
        print(f"  已选中 {sel_n} 个节点")
        box = pg.evaluate(
            """() => { const el=document.querySelector('.react-flow__node[data-id="mov"] .canvas-node');
                 const r=el.getBoundingClientRect(); return {cx:r.left+r.width/2, cy:r.top+24} }""")
        b3 = pg.evaluate(POS)
        pg.mouse.move(box["cx"], box["cy"])
        pg.mouse.down()
        pg.mouse.move(box["cx"] + 37 * b3["zoom"], box["cy"], steps=8)
        pg.wait_for_timeout(300)
        pg.mouse.up()
        pg.wait_for_timeout(600)
        a3 = pg.evaluate(POS)
        rem3 = round(a3["left"] % 16, 2)
        on3 = abs(rem3) < 0.01 or abs(rem3 - 16) < 0.01
        print(f"  拖后：{b3['left']} → {a3['left']}，%16 = {rem3}"
              f"  {'✓ 在网格上' if on3 else '✗ 掉出网格'}")

    api.delete(f"/api/canvases/{cid}")
    print()
    allok = ok and on_grid_mid and on3
    print("判定:", "全部正常" if allok else
          ("松手吸附OK但拖动中不吸附" if not on_grid_mid else "多选拖动掉出网格"))
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())