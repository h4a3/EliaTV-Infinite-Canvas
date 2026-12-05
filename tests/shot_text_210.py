# -*- coding: utf-8 -*-
"""出图：长内容文本节点固定 210 高（内部滚动），以及编辑态。"""
import json
import pathlib
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
OUT = pathlib.Path("E:/EliaTV-Infinite-Canvas/tests/shots")
OUT.mkdir(parents=True, exist_ok=True)

LONG = ("一只橘猫在窗台上伸懒腰，晨光斜射，镜头缓慢推近。\n"
        "它眯起眼睛，尾巴轻轻摆动，窗外有梧桐叶飘落。\n"
        "镜头切到手边的牛奶杯，热气缓缓上升。\n"
        "最后定格在猫的瞳孔特写，里面映出窗外的光影。\n") * 6


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def main():
    cid = api("POST", "/api/canvases", {"name": "__shot_text210__"})["id"]
    try:
        api("PUT", f"/api/canvases/{cid}/graph", {
            "nodes": [{"id": "nt1", "type": "text", "position": {"x": 220, "y": 120},
                       "data": {"title": "文本节点 1", "width": 320, "height": 320,
                                "content": LONG, "meta": {"touched": True}}}],
            "edges": [], "viewport": {"x": 40, "y": 60, "zoom": 1},
        })
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 900, "height": 620})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.evaluate("localStorage.setItem('ic-theme','dark')")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(1800)
            pg.screenshot(path=str(OUT / "text_long_210.png"))
            # 双击进编辑（编辑区同样 210）
            r = pg.evaluate("""() => {
              const el = document.querySelector('.canvas-node');
              const b = el.getBoundingClientRect();
              return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
            }""")
            pg.mouse.dblclick(r["x"], r["y"])
            pg.wait_for_timeout(1500)
            pg.screenshot(path=str(OUT / "text_long_edit_210.png"))
            b.close()
    finally:
        api("DELETE", f"/api/canvases/{cid}")
    print(OUT / "text_long_210.png")
    print(OUT / "text_long_edit_210.png")


if __name__ == "__main__":
    main()
