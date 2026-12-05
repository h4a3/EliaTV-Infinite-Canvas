# -*- coding: utf-8 -*-
"""验证：同样 16:9 的视频节点**尺寸统一**（不会一个 500 宽、一个 580 宽）。

用户实测报的：两个视频节点参数一样，最终显示一大一小。
根因是 `onLoadedMetadata` 只要 `d.width` 有值就直接 return —— 历史节点停在
500 宽（老逻辑按 480 上限算的），新节点是 580 宽。

这里造两条同素材的节点（一条故意写成 500/null），打开画布看是否都被归一成
默认宽度 580 + 视频真实比例（16:9 → 326）。
"""
import json
import pathlib
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
urllib.request.install_opener(build_opener(ProxyHandler({})))

from backend import db  # noqa: E402
from backend.db import query_one  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

db.init()

BASE = "http://127.0.0.1:8100"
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
    row = query_one("SELECT id FROM files WHERE kind='video' ORDER BY created_at DESC LIMIT 1")
    check("素材库里有一个视频文件", bool(row), row and row["id"])
    if not row:
        return 1
    fid = row["id"]

    cid = api("POST", "/api/canvases", {"name": "__size_unify__"})["id"]
    print(f"临时画布 {cid}  素材 file_id={fid}")
    try:
        api("PUT", f"/api/canvases/{cid}/graph", {
            "nodes": [
                # 老节点：宽度停在 500、高度缺失（就是用户截图上面那个）
                {"id": "nvold", "type": "video", "position": {"x": 60, "y": 80},
                 "data": {"title": "视频节点 5", "width": 500, "height": None,
                          "fileId": fid}},
                # 新节点：580×326
                {"id": "nvnew", "type": "video", "position": {"x": 60, "y": 520},
                 "data": {"title": "视频节点 6", "width": 580, "height": 326,
                          "fileId": fid}},
            ],
            "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        })
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1100, "height": 950})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.evaluate("localStorage.setItem('ic-theme','dark')")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(6000)      # 等视频 metadata 加载 + 回写

            sizes = pg.evaluate("""() => {
              return [...document.querySelectorAll('.canvas-node')].map(el => ({
                w: el.offsetWidth, h: el.offsetHeight,
                ratio: +(el.offsetWidth / el.offsetHeight).toFixed(3),
              }));
            }""")
            check("两个节点都渲染出来", len(sizes) == 2, sizes)
            if len(sizes) == 2:
                a, c = sizes
                check("宽度一致（都是 580）", a["w"] == c["w"] == 580, f"{a['w']} vs {c['w']}")
                check("高度一致（16:9 → 326）", a["h"] == c["h"] and abs(a["h"] - 326) <= 1,
                      f"{a['h']} vs {c['h']}")
                check("比例都是 16:9", abs(a["ratio"] - 16 / 9) < 0.02,
                      f"{a['ratio']} / {c['ratio']}")

            # 库里的尺寸也要被回写（刷新不反弹）
            g = api("GET", f"/api/canvases/{cid}/graph")
            for n in g["nodes"]:
                d = n.get("data") or {}
                check(f"{n['id']} 落库尺寸 = 580×326",
                      d.get("width") == 580 and (d.get("height") or 0) >= 325,
                      f"{d.get('width')}×{d.get('height')}")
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
