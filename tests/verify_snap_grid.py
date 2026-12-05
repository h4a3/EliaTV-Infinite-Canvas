# -*- coding: utf-8 -*-
"""量一量网格吸附的真实偏差。

⚠️⚠️ **网格常量必须从源码里读**（2026-10-25 修）：
这个脚本以前写死 `GRID = 26`（那是早期 React Flow `snapGrid` 的值），
而现在代码里的真实常量是 `frontend/src/canvasLayout.ts` 的 `GRID_SIZE = 16`
→ 拿 26 去量一个 16 的网格，**每个落点都会报「偏 12~13px」**，
看起来像吸附坏了，其实落点一直在 16 的整数倍上。
✅ 现在直接 import 源码里的常量，网格再变也不会量错。

背景：画布上的吸附有三处
  ① React Flow 的 `snapToGrid` —— **已全局关闭**（RF 在拖动开始那刻就把 snap 配置
     读进内部上下文，之后改 prop 对本次拖动无效 → 没法「拖组时临时关掉」）
  ② 我们自研的 `onNodesChange` 取整（拖动中按绝对网格取整，保持「咔哒」手感）
  ③ 自研的 `snapNodeOnDrag`（把节点边缘/中心对齐到**其他节点**，阈值 6px）

本脚本拖动节点到随机位置，再读 DOM 的 transform（= flow 坐标 × zoom），
把落点换算回 flow 坐标，检查是不是 GRID_SIZE 的整数倍。
"""
import json
import pathlib
import random
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"


def _grid_size() -> int:
    """从源码里读真实网格常量（读不到就退回 16）。"""
    src = pathlib.Path(__file__).resolve().parent.parent / "frontend" / "src" / "canvasLayout.ts"
    try:
        for line in src.read_text(encoding="utf-8").splitlines():
            if "export const GRID_SIZE" in line and "=" in line:
                return int(line.split("=")[1].split(";")[0].strip())
    except Exception:  # noqa: BLE001
        pass
    return 16


GRID = _grid_size()
ok = True


def check(name, cond, extra=""):
    global ok
    print(f"  {'✓' if cond else '✗'} {name}{(' — ' + str(extra)) if extra else ''}")
    if not cond:
        ok = False


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def flow_pos(pg, nid):
    # ⚠️ 两个坑都踩过：
    #   ① `getComputedStyle().transform` 返回的是 **matrix(a,b,c,d,e,f)**，
    #      正则抠 translate 抠不到 → 必须读 `el.style.transform`（inline 的
    #      "translate(200px, 200px)"）。
    #   ② 别用 DOMMatrixReadOnly：headless 下解析 translate 常得 NaN。
    # scale 从 viewport 的 matrix 里取 a 分量（没有 scale 时为 1）。
    return pg.evaluate("""(id) => {
      const el = document.querySelector(`.react-flow__node[data-id="${id}"]`);
      if (!el) return null;
      const vp = document.querySelector('.react-flow__viewport');
      const mt = (el.style.transform || '').match(
        /translate\\(\\s*(-?[\\d.]+)px\\s*,\\s*(-?[\\d.]+)px\\s*\\)/);
      const mm = (getComputedStyle(vp).transform || '').match(/matrix\\(([^)]+)\\)/);
      if (!mt) return null;
      let scale = 1;
      if (mm) scale = parseFloat(mm[1].split(',')[0]) || 1;
      return { x: parseFloat(mt[1]) / scale, y: parseFloat(mt[2]) / scale, scale,
               raw: el.style.transform };
    }""", nid)


def main():
    cid = api("POST", "/api/canvases", {"name": "__snap_test__"})["id"]
    print(f"临时画布 {cid}  GRID_SIZE={GRID}")
    try:
        api("PUT", f"/api/canvases/{cid}/graph", {
            "nodes": [
                {"id": "n1", "type": "text", "position": {"x": 200, "y": 200},
                 "data": {"title": "文本节点 1", "width": 320, "height": 320, "content": ""}},
                {"id": "n2", "type": "text", "position": {"x": 800, "y": 600},
                 "data": {"title": "文本节点 2", "width": 320, "height": 320, "content": ""}},
            ],
            "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        })
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1300, "height": 950})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(2000)

            # 保证 zoom=1，避免换算误差
            pg.evaluate("""() => {
              const vp = document.querySelector('.react-flow__viewport');
              vp.style.transform = 'translate(0px,0px) scale(1)';
            }""")
            pg.wait_for_timeout(300)

            random.seed(7)
            worst = 0
            samples = []
            for i in range(6):
                box = pg.evaluate("""(id) => {
                  const el = document.querySelector(`.react-flow__node[data-id="${id}"]`);
                  const r = el.getBoundingClientRect();
                  return { x: r.x, y: r.y, w: r.width, h: r.height };
                }""", "n1")
                vp = pg.viewport_size
                dx = random.randint(37, 180)
                dy = random.randint(31, 150)
                sx = box["x"] + box["w"] / 2
                sy = box["y"] + 26          # 拖标题栏附近，避开内部按钮
                if not (0 < sx < vp["width"] and 0 < sy < vp["height"]):
                    continue
                pg.mouse.move(sx, sy)
                pg.mouse.down()
                pg.mouse.move(sx + dx, sy + dy, steps=15)
                pg.mouse.up()
                pg.wait_for_timeout(450)
                p = flow_pos(pg, "n1")
                if not p:
                    continue
                rx = p["x"] % GRID
                ry = p["y"] % GRID
                ex = min(rx, GRID - rx)
                ey = min(ry, GRID - ry)
                worst = max(worst, ex, ey)
                samples.append((round(p["x"], 1), round(p["y"], 1),
                                round(ex, 1), round(ey, 1)))

            print("  落点 (x, y) → 到最近网格线的距离")
            for s in samples:
                print(f"    {s[0]:>8} {s[1]:>8}  →  Δx={s[2]}  Δy={s[3]}")

            check("所有落点都在网格线上", worst <= 0.51, f"最大偏差 {worst}px")

            # ── 多选整体拖动：跟随的节点也必须落在网格线上 ──
            # （以前这里用 Math.round 取整，多选一动就有节点掉出网格）
            print("\n=== 多选整体拖动 ===")
            api("PUT", f"/api/canvases/{cid}/graph", {
                "nodes": [
                    {"id": "n1", "type": "text", "position": {"x": 200, "y": 200},
                     "data": {"title": "文本节点 1", "width": 320, "height": 320, "content": ""}},
                    {"id": "n2", "type": "text", "position": {"x": 800, "y": 600},
                     "data": {"title": "文本节点 2", "width": 320, "height": 320, "content": ""}},
                ],
                "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
            })
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(2000)

            def click_node(nid, ctrl=False):
                box = pg.evaluate("""(id) => {
                  const el = document.querySelector(`.react-flow__node[data-id="${id}"]`);
                  const r = el.getBoundingClientRect();
                  return { x: r.x, y: r.y, w: r.width, h: r.height };
                }""", nid)
                if ctrl:
                    pg.keyboard.down("Control")
                pg.mouse.click(box["x"] + box["w"] / 2, box["y"] + 26)
                if ctrl:
                    pg.keyboard.up("Control")
                pg.wait_for_timeout(250)

            click_node("n1")
            click_node("n2", ctrl=True)
            sel = pg.evaluate(
                "() => document.querySelectorAll('.react-flow__node.selected').length")
            check("已选中两个节点", sel == 2, sel)

            box = pg.evaluate("""() => {
              const el = document.querySelector('.react-flow__node[data-id="n1"]');
              const r = el.getBoundingClientRect();
              return { x: r.x, y: r.y, w: r.width };
            }""")
            sx, sy = box["x"] + box["w"] / 2, box["y"] + 26
            pg.mouse.move(sx, sy)
            pg.mouse.down()
            pg.mouse.move(sx + 137, sy + 91, steps=15)
            pg.mouse.up()
            pg.wait_for_timeout(600)

            worst2 = 0
            for nid in ("n1", "n2"):
                q = flow_pos(pg, nid)
                if not q:
                    check(f"{nid} 能读到位置", False)
                    continue
                ex = min(q["x"] % GRID, GRID - q["x"] % GRID)
                ey = min(q["y"] % GRID, GRID - q["y"] % GRID)
                worst2 = max(worst2, ex, ey)
                print(f"    {nid}: ({round(q['x'],1)}, {round(q['y'],1)})  Δx={round(ex,2)} Δy={round(ey,2)}")
            check("多选整体拖动后都还在网格线上", worst2 <= 0.51, f"最大偏差 {worst2}px")
            b.close()
    finally:
        try:
            api("DELETE", f"/api/canvases/{cid}")
            print(f"已清理临时画布 {cid}")
        except Exception as e:  # noqa: BLE001
            print(f"清理失败: {e}")

    print("\n结果：" + ("吸附准确" if ok else "存在偏差"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())