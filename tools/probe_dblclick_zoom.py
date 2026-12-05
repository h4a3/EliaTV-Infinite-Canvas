"""验证「双击节点卡片任意处 → 放大到 161%」（用户 2026-10-22）。

要验两件事：
  A. 同一张节点卡片的**不同位置**（左上/中部/右下）都能触发，且锚点不漂移；
     已选中节点（多出 composer/功能条）也一样。
  B. **三种节点类型**（image / video / text）都生效。

⚠️⚠️ 两条测试纪律（都是实测踩出来的）：
  ① **自建小画布**来测各类型，不要用 `d11ea02b04e9`（32 节点铺到 5000px 宽，
     fitView 会把 zoom 压到 0.13、所有节点屏幕坐标跑到视口外如x=-2430，
     双击点落在 null 上 → **误报「双击无效」**）。这里自建 3 节点画布。
  ② 锚点判据：双击前后，该屏幕点对应的 **flow 坐标不变** → 缩放不甩飞。

跑法：.venv/Scripts/python.exe tools/probe_dblclick_zoom.py
"""
import pathlib
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "153fdbe60cd2"
TARGET = 1.61
SHOT = pathlib.Path(__file__).with_name("dblclick_zoom.png")

ZOOM = """
() => {
  const m = new DOMMatrixReadOnly(
    getComputedStyle(document.querySelector('.react-flow__viewport')).transform);
  return +m.a.toFixed(4);
}
"""

FLOW_AT = """
([x, y]) => {
  const m = new DOMMatrixReadOnly(
    getComputedStyle(document.querySelector('.react-flow__viewport')).transform);
  return [ +((x - m.e) / m.a).toFixed(2), +((y - m.f) / m.a).toFixed(2) ];
}
"""


def main() -> int:
    fails = []
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1600, "height": 950})

        # ── A. 同一张卡片的不同位置 ──────────────────────────────────
        pg.goto(f"{BASE}/#/c/{CANVAS}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3000)
        nid = pg.evaluate(
            """() => { const n = [...document.querySelectorAll('.react-flow__node')]
                 .find(x => x.querySelector('.canvas-node img'));
                 return n ? n.getAttribute('data-id') : null; }"""
        )
        print(f"A. 目标节点 {nid}")
        if not nid:
            print("!! 没找到带图节点")
            return 2

        fit = pg.query_selector(".react-flow__controls-fitview")
        if fit:
            fit.click()
            pg.wait_for_timeout(800)

        def card_rect():
            return pg.evaluate(
                """(id) => { const e = document.querySelector(
                     '.react-flow__node[data-id="' + id + '"] .canvas-node');
                   const r = e.getBoundingClientRect();
                   return { l: r.left, t: r.top, w: r.width, h: r.height }; }""",
                nid,
            )

        for name, fx, fy in [("卡片左上", 0.18, 0.18), ("卡片中部", 0.5, 0.5),
                            ("卡片右下", 0.82, 0.82)]:
            c = card_rect()
            cx = round(c["l"] + c["w"] * fx)
            cy = round(c["t"] + c["h"] * fy)
            before_flow = pg.evaluate(FLOW_AT, [cx, cy])
            pg.mouse.move(cx, cy)
            pg.wait_for_timeout(120)
            pg.mouse.dblclick(cx, cy)
            pg.wait_for_timeout(750)
            z = pg.evaluate(ZOOM)
            after_flow = pg.evaluate(FLOW_AT, [cx, cy])
            drift = (round(abs(after_flow[0] - before_flow[0]), 2),
                     round(abs(after_flow[1] - before_flow[1]), 2))
            ok_z = abs(z - TARGET) < 0.01
            ok_d = drift[0] < 3 and drift[1] < 3
            print(f"   {name}: zoom={z}{'✓' if ok_z else '✗'}  锚点漂移 {drift}"
                  f"{'✓' if ok_d else '✗'}")
            if not ok_z:
                fails.append(f"{name} zoom={z}")
            if not ok_d:
                fails.append(f"{name} 锚点漂移 {drift}")

        # 已选中节点（多出 composer/工具条，内部 stopPropagation 更多）
        c = card_rect()
        pg.mouse.click(round(c["l"] + c["w"] / 2), round(c["t"] + 24))
        pg.wait_for_timeout(700)
        c = card_rect()
        pg.mouse.dblclick(round(c["l"] + c["w"] / 2), round(c["t"] + c["h"] * 0.7))
        pg.wait_for_timeout(750)
        z = pg.evaluate(ZOOM)
        ok = abs(z - TARGET) < 0.01
        print(f"   已选中节点上双击: zoom={z}{'✓' if ok else '✗'}")
        if not ok:
            fails.append(f"已选中节点 zoom={z}")

        # ── B. 三种节点类型（自建小画布，见文件头纪律①）───────────────
        print("B. 三种节点类型")
        api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
        files = api.get("/api/files").json()
        fid = next((f["id"] for f in (files.get("files") or []) if f.get("kind") == "image"), None)
        cv = api.post("/api/canvases", json={"name": "__dblz", "ratio": "16:9"}).json()
        cid2 = cv.get("id") or cv.get("canvas", {}).get("id")
        api.put(f"/api/canvases/{cid2}/graph", json={"nodes": [
            {"id": "i1", "type": "image", "position": {"x": 100, "y": 100},
             "data": {"title": "图片", "fileId": fid, "width": 300, "height": 220}},
            {"id": "v1", "type": "video", "position": {"x": 560, "y": 100},
             "data": {"title": "视频", "fileId": fid, "width": 300, "height": 220}},
            {"id": "t1", "type": "text", "position": {"x": 100, "y": 420},
             "data": {"title": "文本", "content": "测试", "width": 300, "height": 220}},
        ], "edges": []})
        pg.goto(f"{BASE}/#/c/{cid2}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3000)
        for tid, label in [("i1", "图片"), ("v1", "视频"), ("t1", "文本")]:
            c = pg.evaluate(
                """(id) => { const e = document.querySelector(
                     '.react-flow__node[data-id="' + id + '"] .canvas-node');
                   const r = e.getBoundingClientRect();
                   return [Math.round(r.left + r.width / 2), Math.round(r.top + r.height / 2)]; }""",
                tid,
            )
            pg.mouse.move(c[0], c[1])
            pg.wait_for_timeout(150)
            pg.mouse.dblclick(c[0], c[1])
            pg.wait_for_timeout(750)
            z = pg.evaluate(ZOOM)
            ok = abs(z - TARGET) < 0.01
            print(f"   {label}节点: zoom={z}{'✓' if ok else '✗'}")
            if not ok:
                fails.append(f"{label}节点 zoom={z}")
        api.delete(f"/api/canvases/{cid2}")

        pg.goto(f"{BASE}/#/c/{CANVAS}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(2500)
        pg.screenshot(path=str(SHOT))
        br.close()

    print()
    print("判定:", "全部通过" if not fails else "；".join(fails))
    print("截图:", SHOT)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())