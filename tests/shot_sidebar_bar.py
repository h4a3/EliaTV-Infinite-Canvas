# -*- coding: utf-8 -*-
"""给「模型选择 / 选择 Skill」新底栏出两张图，方便直接看效果。"""
import json
import pathlib
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
OUT = pathlib.Path("E:/EliaTV-Infinite-Canvas/tests/shots")
OUT.mkdir(parents=True, exist_ok=True)


def main():
    req = urllib.request.Request(BASE + "/api/canvases", method="POST",
                                 data=json.dumps({"name": "__shot_bar__"}).encode(),
                                 headers={"Content-Type": "application/json"})
    cid = json.loads(urllib.request.urlopen(req, timeout=15).read())["id"]
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.wait_for_timeout(3500)
            btn = pg.query_selector("[data-ai-dock-btn]")
            box = btn.bounding_box()
            pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            pg.wait_for_timeout(1500)

            # 1) 底栏（输入区那一段）
            aside = pg.query_selector("aside")
            ab = aside.bounding_box()
            pg.screenshot(path=str(OUT / "bar_default.png"),
                          clip={"x": ab["x"], "y": ab["y"] + ab["height"] - 210,
                                "width": ab["width"], "height": 210})

            # 选个模型，让按钮显示模型名
            mbtn = pg.query_selector('button.ds-tool[title="选择模型"]')
            mb = mbtn.bounding_box()
            pg.mouse.click(mb["x"] + mb["width"] / 2, mb["y"] + mb["height"] / 2)
            pg.wait_for_timeout(1500)
            pg.screenshot(path=str(OUT / "bar_model_panel.png"))
            first = pg.query_selector(".mp-list .mp-item")
            fb = first.bounding_box()
            pg.mouse.click(fb["x"] + fb["width"] / 2, fb["y"] + fb["height"] / 2)
            pg.wait_for_timeout(1000)

            # 2) Skill 面板
            sbtn = pg.query_selector('button.ds-tool[title="选择 Skill"]')
            sb = sbtn.bounding_box()
            pg.mouse.click(sb["x"] + sb["width"] / 2, sb["y"] + sb["height"] / 2)
            pg.wait_for_timeout(1500)
            pg.screenshot(path=str(OUT / "bar_skill_panel.png"))
            b.close()
    finally:
        r = urllib.request.Request(f"{BASE}/api/canvases/{cid}", method="DELETE")
        urllib.request.urlopen(r, timeout=10)
    for p in sorted(OUT.glob("bar_*.png")):
        print(p)


if __name__ == "__main__":
    main()
