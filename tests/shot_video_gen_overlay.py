# -*- coding: utf-8 -*-
"""出图：视频节点生成中的居中浮层（对齐图片节点一比一）。"""
import json
import pathlib
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
urllib.request.install_opener(build_opener(ProxyHandler({})))

from backend import db  # noqa: E402
from backend.db import execute, now  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

db.init()

BASE = "http://127.0.0.1:8100"
OUT = pathlib.Path("E:/EliaTV-Infinite-Canvas/tests/shots")
OUT.mkdir(parents=True, exist_ok=True)
TASK_ID = "__shot_overlay__"


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def main():
    cid = api("POST", "/api/canvases", {"name": "__shot_overlay__"})["id"]
    try:
        api("PUT", f"/api/canvases/{cid}/graph", {
            "nodes": [{"id": "nvid1", "type": "video",
                       "position": {"x": 160, "y": 130},
                       "data": {"title": "视频节点 1", "width": 580, "height": 326}}],
            "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        })
        execute("DELETE FROM tasks WHERE id=?", (TASK_ID,))
        execute(
            "INSERT INTO tasks(id,canvas_id,source_node_id,provider,provider_task_id,"
            "status,params,result,error,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (TASK_ID, cid, "nvid1", "custom", "", "running",
             json.dumps({"prompt": "x"}),
             json.dumps({"progress": "豆包· 等你确认：豆包要求先确认参数",
                         "account_id": "acc01"}),
             None, now(), now()))
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1100, "height": 760})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.evaluate("localStorage.setItem('ic-theme','dark')")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(6000)
            r = pg.evaluate("""() => {
              const el = document.querySelector('.canvas-node');
              const b = el.getBoundingClientRect();
              return { x: b.x, y: b.y, width: b.width, height: b.height };
            }""")
            pg.screenshot(path=str(OUT / "video_gen_overlay.png"),
                          clip={"x": max(0, r["x"] - 40), "y": max(0, r["y"] - 40),
                                "width": r["width"] + 80, "height": r["height"] + 80})
            b.close()
    finally:
        execute("DELETE FROM tasks WHERE id=?", (TASK_ID,))
        api("DELETE", f"/api/canvases/{cid}")
    print(OUT / "video_gen_overlay.png")


if __name__ == "__main__":
    main()
