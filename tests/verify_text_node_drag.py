# -*- coding: utf-8 -*-
"""验证文本节点：**正文区域能拖动节点**，滚轮滚内容而不是缩放画布。

背景（用户报「无法拖动」）：
    给内容区加 `nodrag` 能让 React Flow 收不到拖拽起点，结果在正文区域
    按住鼠标拖不动节点 —— 卡片看着正常，就是搬不动。
    `nowheel` 要留着（否则滚轮会把画布缩放），`nodrag` 必须去掉。
"""
import json
import pathlib
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
LONG = "这是一段用于验证滚动与拖动的长文本。" * 40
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


def main():
    cid = api("POST", "/api/canvases", {"name": "__drag_test__"})["id"]
    print(f"临时画布 {cid}")
    try:
        api("PUT", f"/api/canvases/{cid}/graph", {
            "nodes": [
                {"id": "t1", "type": "text", "position": {"x": 120, "y": 120},
                 "data": {"title": "文本节点 1", "width": 320, "height": 320,
                          "content": LONG, "meta": {"touched": True}}},
                {"id": "t2", "type": "text", "position": {"x": 120, "y": 600},
                 "data": {"title": "文本节点 2", "width": 320, "height": 320, "content": ""}},
            ],
            "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        })
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1200, "height": 950})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(2500)

            def rect_of(title):
                # ⚠️ 高度必须用 offsetHeight（布局尺寸）。画布打开时会自动 fitView
                # 缩放到 ~0.9，getBoundingClientRect 量出来是 210×0.9075=190.6，
                # 会被误判成「高度不对」（第一版就踩了）。
                return pg.evaluate("""(t) => {
                  const el = [...document.querySelectorAll('.react-flow__node')]
                    .find(e => (e.innerText || '').includes(t));
                  if (!el) return null;
                  const r = el.getBoundingClientRect();
                  return { x: r.x, y: r.y, w: r.width, h: r.height,
                           layoutH: el.offsetHeight };
                }""", title)

            # ── ① 在正文区域拖动（有内容节点）──
            r1 = rect_of("文本节点 1")
            check("有内容节点渲染出来", bool(r1), r1)
            if r1:
                h = r1["layoutH"]
                check("有内容节点高度 = 210（布局高度）", abs(h - 210) < 1, h)
                sx, sy = r1["x"] + r1["w"] / 2, r1["y"] + h / 2
                vp = pg.viewport_size
                check("拖动起点在视口内",
                      0 < sx < vp["width"] and 0 < sy < vp["height"], (sx, sy))
                pg.mouse.move(sx, sy)
                pg.mouse.down()
                pg.mouse.move(sx + 140, sy + 90, steps=12)
                pg.mouse.up()
                pg.wait_for_timeout(700)
                r2 = rect_of("文本节点 1")
                moved = bool(r2) and (abs(r2["x"] - r1["x"]) > 60 or abs(r2["y"] - r1["y"]) > 40)
                check("正文区域可以拖动节点", moved,
                      f"{round(r1['x'])},{round(r1['y'])} → {round(r2['x'])},{round(r2['y'])}"
                      if r2 else "节点消失")

            # ── ② 在空态区域拖动 ──
            r3 = rect_of("文本节点 2")
            if r3:
                check("空节点高度 = 320（正方形）", abs(r3["layoutH"] - 320) < 1, r3["layoutH"])
                sx, sy = r3["x"] + r3["w"] / 2, r3["y"] + r3["h"] / 2
                pg.mouse.move(sx, sy)
                pg.mouse.down()
                pg.mouse.move(sx + 100, sy - 70, steps=12)
                pg.mouse.up()
                pg.wait_for_timeout(700)
                r4 = rect_of("文本节点 2")
                moved = bool(r4) and (abs(r4["x"] - r3["x"]) > 50 or abs(r4["y"] - r3["y"]) > 40)
                check("空态区域可以拖动节点", moved,
                      f"{round(r3['x'])},{round(r3['y'])} → {round(r4['x'])},{round(r4['y'])}"
                      if r4 else "节点消失")

            # ── ③ 滚轮：滚内容，不缩放画布 ──
            r5 = rect_of("文本节点 1")
            if r5:
                sx, sy = r5["x"] + r5["w"] / 2, r5["y"] + r5["h"] / 2
                z0 = pg.evaluate(
                    "() => document.querySelector('.react-flow__viewport').style.transform")
                pg.mouse.move(sx, sy)
                pg.mouse.wheel(0, 300)
                pg.wait_for_timeout(500)
                st = pg.evaluate(
                    "() => { const v = document.querySelector('.node-body .flex-1');"
                    " return v ? v.scrollTop : -1; }")
                z1 = pg.evaluate(
                    "() => document.querySelector('.react-flow__viewport').style.transform")
                check("滚轮滚的是内容", st > 0, st)
                check("滚轮没有缩放画布", z0 == z1, f"{z0} vs {z1}")
            b.close()
    finally:
        try:
            api("DELETE", f"/api/canvases/{cid}")
            print(f"已清理临时画布 {cid}")
        except Exception as e:  # noqa: BLE001
            print(f"清理失败: {e}")

    print("\n结果：" + ("全部通过" if ok else "有失败项"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())