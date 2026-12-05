"""验证框选组 ⊕：磁吸跟随 + 连线起点来自框选组（而非组内节点）。

用户反馈：
  ① 「框选组⊕不跟鼠标」→ ⊕ 要带 `data-group-handle` 才能被 Editor 的磁吸逻辑（--gx/--gy）命中。
  ② 「拖动⊕直接取消框选了，无效」→ 连线起点必须是虚拟节点 `__cv_group_grip__`，
     不能是组内节点（否则拖出来的是单个节点的连线）。
"""
import pathlib
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
SHOT = pathlib.Path(__file__).with_name("group_connect_final.png")

PICK_RIGHT = """
() => {
  const ds = [...document.querySelectorAll('.react-flow__node-group-grip .port-plus-dot')];
  if (!ds.length) return null;
  let best = null, bx = -1;
  for (const x of ds) {
    const b = x.getBoundingClientRect();
    if (b.left > bx) { bx = b.left; best = x; }
  }
  const r = best.getBoundingClientRect();
  return [Math.round(r.left + r.width / 2), Math.round(r.top + r.height / 2)];
}
"""

MAGNET = """
() => {
  const ds = [...document.querySelectorAll('.port-plus-dot[data-group-handle]')];
  if (!ds.length) return null;
  let best = null, bx = -1;
  for (const x of ds) {
    const b = x.getBoundingClientRect();
    if (b.left > bx) { bx = b.left; best = x; }
  }
  if (!best) return null;
  return {
    magnet: best.classList.contains('magnet'),
    gx: best.style.getPropertyValue('--gx') || '0px',
    gy: best.style.getPropertyValue('--gy') || '0px',
    transform: getComputedStyle(best).transform.slice(0, 44),
  };
}
"""


def box_select(pg, pts, spot):
    x1 = max(q["r"] for q in pts) + 25
    y1 = max(q["b"] for q in pts) + 25
    pg.keyboard.down("Shift")
    pg.mouse.move(spot[0], spot[1])
    pg.mouse.down()
    pg.mouse.move((spot[0] + x1) / 2, (spot[1] + y1) / 2, steps=6)
    pg.mouse.move(x1, y1, steps=8)
    pg.wait_for_timeout(200)
    pg.mouse.up()
    pg.keyboard.up("Shift")
    pg.wait_for_timeout(2200)


def main() -> int:
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__fin", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    files = api.get("/api/files").json()
    fid = next((f["id"] for f in (files.get("files") or []) if f.get("kind") == "image"), None)
    if not fid:
        api.delete(f"/api/canvases/{cid}")
        raise SystemExit("!! 没有图片素材")

    cases = [
        ([(150, 150), (480, 150)], "2 节点一行"),
        ([(150, 150), (480, 150), (810, 150)], "3 节点一行"),
        ([(150, 150), (480, 150), (150, 410)], "3 节点 L 形"),
        ([(150, 150), (480, 150), (150, 410), (480, 410)], "4 节点方形"),
        ([(150, 150), (1000, 150)], "极扁宽框"),
    ]

    ok = 0
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        for pos, label in cases:
            nodes = [
                {
                    "id": chr(97 + i), "type": "image",
                    "position": {"x": x, "y": y},
                    "data": {"title": chr(97 + i), "fileId": fid, "width": 240, "height": 170},
                }
                for i, (x, y) in enumerate(pos)
            ]
            api.put(f"/api/canvases/{cid}/graph", json={"nodes": nodes, "edges": []})
            pg = br.new_page(viewport={"width": 1600, "height": 950})
            pg.goto(f"{BASE}/#/c/{cid}?t={int(time.time() * 1000)}")
            pg.wait_for_selector(".react-flow__node", timeout=25000)
            pg.wait_for_timeout(2500)
            pts = pg.evaluate(
                """() => [...document.querySelectorAll('.react-flow__node')].map(n => {
                     const r = n.querySelector('.canvas-node')?.getBoundingClientRect()
                     return r ? { l: r.left, t: r.top, r: r.right, b: r.bottom } : null
                   }).filter(Boolean)""")
            spot = pg.evaluate(
                """() => { const pn = document.querySelector('.react-flow__pane').getBoundingClientRect()
                  for (let y = 0.06; y < 0.6; y += 0.04)
                    for (let x = 0.04; x < 0.7; x += 0.04) {
                      const X = pn.left + pn.width * x, Y = pn.top + pn.height * y
                      const e = document.elementFromPoint(X, Y)
                      if (e && e.classList.contains('react-flow__pane')) return [X, Y]
                  }
                  return null }""")
            box_select(pg, pts, spot)
            d = pg.evaluate(PICK_RIGHT)
            if not d:
                print(f"{label}: ✗ 无 ⊕")
                pg.close()
                continue
            # 鼠标靠近 ⊕，检查磁吸跟随
            pg.mouse.move(d[0] - 22, d[1])
            pg.wait_for_timeout(200)
            pg.mouse.move(d[0], d[1], steps=6)
            pg.wait_for_timeout(500)
            mag = pg.evaluate(MAGNET)
            pg.evaluate("()=>{window.__cvConnEnd=null; window.__cvConnStart=null}")
            pg.mouse.down()
            pg.wait_for_timeout(200)
            pg.mouse.move(d[0] + 90, d[1] + 80, steps=8)
            pg.wait_for_timeout(300)
            pg.mouse.up()
            pg.wait_for_timeout(1200)
            end = pg.evaluate("()=>window.__cvConnEnd")
            good = bool(end and end.get("from") == "__cv_group_grip__")
            print(f"{label}: ⊕@{d[0]},{d[1]} 磁吸={mag}")
            print(f"    end={end}", "→ 框选组 ✓" if good else ("→ 组内节点 ✗" if end else "✗ 未触发"))
            if good:
                ok += 1
            pg.close()
        # 截图：重新框选一次并让 ⊕ 显现
        nodes = [
            {
                "id": chr(97 + i), "type": "image", "position": {"x": x, "y": y},
                "data": {"title": f"节点 {chr(97+i).upper()}", "fileId": fid, "width": 240, "height": 170},
            }
            for i, (x, y) in enumerate([(150, 150), (480, 150), (150, 410)])
        ]
        api.put(f"/api/canvases/{cid}/graph", json={"nodes": nodes, "edges": []})
        pg = br.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/#/c/{cid}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(2500)
        pts = pg.evaluate(
            """() => [...document.querySelectorAll('.react-flow__node')].map(n => {
                 const r = n.querySelector('.canvas-node')?.getBoundingClientRect()
                 return r ? { l: r.left, t: r.top, r: r.right, b: r.bottom } : null
               }).filter(Boolean)""")
        spot = pg.evaluate(
            """() => { const pn = document.querySelector('.react-flow__pane').getBoundingClientRect()
              for (let y = 0.06; y < 0.6; y += 0.04)
                for (let x = 0.04; x < 0.7; x += 0.04) {
                  const X = pn.left + pn.width * x, Y = pn.top + pn.height * y
                  const e = document.elementFromPoint(X, Y)
                  }
                  if (e && e.classList.contains('react-flow__pane')) return [X, Y]
              return null }""")
        box_select(pg, pts, spot)
        d = pg.evaluate(PICK_RIGHT)
        if d:
            pg.mouse.move(d[0] - 20, d[1] - 10)
            pg.wait_for_timeout(200)
            pg.mouse.move(d[0], d[1], steps=4)
            pg.wait_for_timeout(600)
        pg.screenshot(path=str(SHOT))
        pg.close()
        br.close()
    api.delete(f"/api/canvases/{cid}")
    print()
    print(f"连线起点正确来自框选组: {ok}/{len(cases)}")
    print("截图:", SHOT)
    return 0 if ok == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())