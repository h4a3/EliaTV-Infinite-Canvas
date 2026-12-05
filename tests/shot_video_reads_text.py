# -*- coding: utf-8 -*-
"""出图：视频节点自动带入上游文本节点内容 + 文本节点编辑区 210。"""
import json
import pathlib
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
OUT = pathlib.Path("E:/EliaTV-Infinite-Canvas/tests/shots")
OUT.mkdir(parents=True, exist_ok=True)
TEXT = "一只橘猫在窗台上伸懒腰，晨光斜射，镜头缓慢推近"


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def main():
    cid = api("POST", "/api/canvases", {"name": "__shot_read_text__"})["id"]
    try:
        api("PUT", f"/api/canvases/{cid}/graph", {
            "nodes": [
                {"id": "ntext0001", "type": "text", "position": {"x": 40, "y": 120},
                 "data": {"title": "文本节点 1", "content": TEXT,
                          "width": 320, "height": 210, "meta": {"touched": True}}},
                {"id": "nvid00001", "type": "video", "position": {"x": 470, "y": 100},
                 "data": {"title": "视频节点 1", "width": 580, "height": 326}},
            ],
            "edges": [{"id": "e1", "source": "ntext0001", "target": "nvid00001"}],
            "viewport": {"x": 20, "y": 80, "zoom": 1},
        })
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 940})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.evaluate("localStorage.setItem('ic-theme','dark')")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(2000)
            # 选中视频节点 → composer 出现并已带入上游内容
            box = pg.evaluate("""() => {
              const els = [...document.querySelectorAll('.react-flow__node')];
              const el = els.find(e => (e.innerText || '').includes('视频节点'));
              const r = el.getBoundingClientRect();
              return { x: r.x + r.width / 2, y: r.y + 40 };
            }""")
            pg.mouse.click(box["x"], box["y"])
            pg.wait_for_timeout(1200)
            pg.screenshot(path=str(OUT / "video_reads_text.png"),
                          clip={"x": 0, "y": 0, "width": 1440, "height": 940})

            # 文本节点编辑区（按真实坐标双击，别用硬编码 —— 点偏会弹出右键菜单）
            tbox = pg.evaluate("""() => {
              const els = [...document.querySelectorAll('.react-flow__node')];
              const el = els.find(e => (e.innerText || '').includes('文本节点'));
              const r = el.getBoundingClientRect();
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
            }""")
            pg.mouse.dblclick(tbox["x"], tbox["y"])
            pg.wait_for_timeout(1400)
            pg.screenshot(path=str(OUT / "text_edit_210.png"))
            b.close()
    finally:
        api("DELETE", f"/api/canvases/{cid}")
    for p in sorted(OUT.glob("video_reads_text.png")) + sorted(OUT.glob("text_edit_210.png")):
        print(p)


if __name__ == "__main__":
    main()
