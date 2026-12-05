# -*- coding: utf-8 -*-
"""出图：空视频节点（16:9）+ 参数面板（时长 4-30 滑杆）。"""
import json
import pathlib
import time
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
OUT = pathlib.Path("E:/EliaTV-Infinite-Canvas/tests/shots")
OUT.mkdir(parents=True, exist_ok=True)


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def click_menu_item(pg, label, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if pg.evaluate("""(label) => {
          const el = [...document.querySelectorAll('button, [role=button]')]
            .filter(b => (b.innerText || '').trim() === label)
            .find(b => b.offsetParent !== null && b.getBoundingClientRect().width > 0)
          if (!el) return false
          el.click(); return true
        }""", label):
            return
        time.sleep(0.15)
    raise AssertionError(label)


def main():
    cid = api("POST", "/api/canvases", {"name": "__shot_video_node__"})["id"]
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            # headless 的 prefers-color-scheme 默认是 light，而用户用的是深色主题 ——
            # 先写死主题再 reload，出的图才和用户看到的一致。
            pg.evaluate("localStorage.setItem('ic-theme','dark')")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__pane", timeout=20000)
            pg.wait_for_timeout(1200)
            c = pg.evaluate("""() => {
              const r = document.querySelector('.react-flow').getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
            }""")
            pg.mouse.click(c["x"] - 150, c["y"] - 260, button="right")
            pg.wait_for_timeout(400)
            click_menu_item(pg, "添加节点")
            pg.wait_for_timeout(400)
            click_menu_item(pg, "视频")
            pg.wait_for_timeout(1800)
            # 取消选中：点画布空白，得到「纯空节点」的样子
            pg.mouse.click(c["x"] + 380, c["y"] + 320)
            pg.wait_for_timeout(800)
            r = pg.evaluate("""() => {
              const el = document.querySelector('.react-flow__node .canvas-node');
              const r = el.getBoundingClientRect();
              return { x: r.x, y: r.y, width: r.width, height: r.height };
            }""")
            pg.screenshot(path=str(OUT / "video_node_16x9.png"),
                          clip={"x": r["x"] - 26, "y": r["y"] - 30,
                                "width": r["width"] + 52, "height": r["height"] + 60})

            # 选中 → 打开参数面板
            pg.mouse.click(r["x"] + r["width"] / 2, r["y"] + r["height"] / 2)
            pg.wait_for_timeout(700)
            pill = pg.query_selector(".composer-pill.vid-sum")
            pb = pill.bounding_box()
            pg.mouse.click(pb["x"] + pb["width"] / 2, pb["y"] + pb["height"] / 2)
            pg.wait_for_timeout(800)
            pg.screenshot(path=str(OUT / "video_param_4_30.png"))
            b.close()
    finally:
        api("DELETE", f"/api/canvases/{cid}")
    for p in sorted(OUT.glob("video_*.png")):
        print(p)


if __name__ == "__main__":
    main()
