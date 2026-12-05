"""读 React Flow 内部状态，确认框选组虚拟节点的 handleBounds 是否写入。

背景：pointerdown 已确认落在 Handle 上（探针 isHandle=true），
     但连线不出 → @xyflow/system 的 getHandle() 读
     nodeLookup.internals.handleBounds 返回空。

做法：在页面里通过 React fiber 上溯拿到节点对象，比较
     「普通节点」与「框选组虚拟节点」的 handleBounds。
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

# 从 DOM 元素上溯 React fiber，找 memoizedProps.id 匹配、且带 node.internals 的
FIBER_PROBE = """
() => {
  const grab = (sel) => {
    const el = document.querySelector(sel);
    if (!el) return { sel, no: 'element' };
    const fk = Object.keys(el).find(k => k.startsWith('__reactFiber'));
    if (!fk) return { sel, no: 'fiber' };
    let f = el[fk], d = 0, best = null;
    while (f && d < 60) {
      const p = f.memoizedProps;
      if (p && typeof p === 'object' && p.node && p.node.internals) {
        best = {
          id: p.node.id,
          hbKeys: p.node.internals.handleBounds ? Object.keys(p.node.internals.handleBounds) : null,
          hbCount: p.node.internals.handleBounds
            ? Object.values(p.node.internals.handleBounds).filter(Boolean).length : 0,
          w: p.node.measured?.width, h: p.node.measured?.height,
        };
        break;
      }
      f = f.return; d++;
    }
    return { sel, best };
  };
  return [
    grab('.react-flow__node-group-grip'),
    grab('.react-flow__node[data-id]'),
  ];
}
"""


def main() -> int:
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__hbp", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    files = api.get("/api/files").json()
    fid = next((f["id"] for f in (files.get("files") or []) if f.get("kind") == "image"), None)
    api.put(f"/api/canvases/{cid}/graph", json={"nodes": [
        {"id": "a", "type": "image", "position": {"x": 150, "y": 150},
         "data": {"title": "a", "fileId": fid, "width": 240, "height": 170}},
        {"id": "b", "type": "image", "position": {"x": 460, "y": 150},
         "data": {"title": "b", "fileId": fid, "width": 240, "height": 170}},
    ], "edges": []})

    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/#/c/{cid}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(2500)
        pts = pg.evaluate(
            """() => [...document.querySelectorAll('.react-flow__node')].map(n => {
                 const r = n.querySelector('.canvas-node')?.getBoundingClientRect();
                 return r ? { l: r.left, t: r.top, r: r.right, b: r.bottom } : null;
               }).filter(Boolean)"""
        )
        spot = pg.evaluate(
            """() => { const pn = document.querySelector('.react-flow__pane').getBoundingClientRect();
              for (let y = 0.06; y < 0.6; y += 0.04)
                for (let x = 0.04; x < 0.7; x += 0.04) {
                  const X = pn.left + pn.width * x, Y = pn.top + pn.height * y;
                  const e = document.elementFromPoint(X, Y);
                  if (e && e.classList.contains('react-flow__pane')) return [X, Y]; }
              return null; }"""
        )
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
        pg.wait_for_timeout(1500)

        res = pg.evaluate(FIBER_PROBE)
        for r in res:
            print(r)
        br.close()
    api.delete(f"/api/canvases/{cid}")
    return 0


if __name__ == "__main__":
    sys.exit(main())