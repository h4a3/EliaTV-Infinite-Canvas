# -*- coding: utf-8 -*-
"""出图：设置页「模型与账号」的三板块 + 默认模型 + 配置检查。"""
import json
import pathlib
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


def main():
    cid = api("POST", "/api/canvases", {"name": "__shot_settings__"})["id"]
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 980})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.evaluate("localStorage.setItem('ic-theme','dark')")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node, .react-flow__pane", timeout=20000)
            pg.wait_for_timeout(2500)

            btn = pg.query_selector('button[title="设置"]')
            box = btn.bounding_box()
            pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            pg.wait_for_timeout(1800)

            # 顶部（三板块的头两个）
            pg.screenshot(path=str(OUT / "settings_models_1.png"))
            # 滚到中部（豆包板块）
            pg.evaluate("""() => {
              const sc = [...document.querySelectorAll('div')]
                .find(d => d.className.includes('overflow-y-auto')
                          && d.scrollHeight > d.clientHeight + 200);
              if (sc) sc.scrollTop = 760;
            }""")
            pg.wait_for_timeout(700)
            pg.screenshot(path=str(OUT / "settings_models_2.png"))
            # 滚到底（默认模型 + 配置检查）
            pg.evaluate("""() => {
              const sc = [...document.querySelectorAll('div')]
                .find(d => d.className.includes('overflow-y-auto')
                          && d.scrollHeight > d.clientHeight + 200);
              if (sc) sc.scrollTop = sc.scrollHeight;
            }""")
            pg.wait_for_timeout(2500)
            pg.screenshot(path=str(OUT / "settings_models_3.png"))
            b.close()
    finally:
        api("DELETE", f"/api/canvases/{cid}")
    for p in sorted(OUT.glob("settings_models_*.png")):
        print(p)


if __name__ == "__main__":
    main()
