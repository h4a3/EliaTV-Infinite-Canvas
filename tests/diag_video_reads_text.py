# -*- coding: utf-8 -*-
"""诊断：视频节点能不能读到「上游文本节点自己编写的内容」。

做法：直接往库里写一个「文本节点(有 content) + 视频节点 + 连线」的画布，
打开页面看视频节点是否
  ① 显示「已读取 1 个文本节点」
  ② composer 输入框里自动带上了那段文字

这样只测**读取链路**，不掺和拖线交互；若这里通过但用户仍读不到，
问题就在「文本节点的内容没落库」或「连线方向反了」。
"""
import json
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
TEXT = "一只橘猫在窗台上伸懒腰，晨光斜射"


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def main():
    cid = api("POST", "/api/canvases", {"name": "__read_text__"})["id"]
    print(f"临时画布 {cid}")
    try:
        api("PUT", f"/api/canvases/{cid}/graph", {
            "nodes": [
                {"id": "ntext0001", "type": "text", "position": {"x": 0, "y": 200},
                 "data": {"title": "文本节点 1", "content": TEXT,
                          "width": 320, "height": 320,
                          "meta": {"touched": True}}},
                {"id": "nvid00001", "type": "video", "position": {"x": 460, "y": 180},
                 "data": {"title": "视频节点 1", "width": 580, "height": 326}},
            ],
            "edges": [{"id": "e1", "source": "ntext0001", "target": "nvid00001",
                       "sourceHandle": None, "targetHandle": None}],
            "viewport": {"x": 120, "y": 120, "zoom": 1},
        })
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            pg.evaluate and None
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.evaluate("localStorage.setItem('ic-theme','dark')")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(2000)

            # 选中视频节点（真实鼠标）
            box = pg.evaluate("""() => {
              const els = [...document.querySelectorAll('.react-flow__node')];
              const el = els.find(e => (e.innerText || '').includes('视频节点'));
              if (!el) return null;
              const r = el.getBoundingClientRect();
              return { x: r.x + r.width / 2, y: r.y + 40 };
            }""")
            print(f"  视频节点位置: {box}")
            if box:
                pg.mouse.click(box["x"], box["y"])
                pg.wait_for_timeout(1000)

            info = pg.evaluate("""() => {
              const apart = document.querySelector('aside');
              const hint = [...document.querySelectorAll('.canvas-node, .node-composer, aside')]
                .map(el => el.innerText || '').join('\\n');
              const ta = document.querySelector('.node-composer textarea');
              return {
                readHint: (hint.match(/已读取\\s*\\d+\\s*个文本节点/) || [''])[0],
                autoHint: (hint.match(/已自动读取\\s*\\d+\\s*个文本节点/) || [''])[0],
                promptValue: ta ? ta.value : null,
              };
            }""")
            print(f"  读取提示: {info['readHint'] or info['autoHint'] or '（无）'}")
            print(f"  composer 内容: {info['promptValue']!r}")
            ok = (TEXT in (info["promptValue"] or ""))
            print(("  ✓ 视频节点已读到文本节点内容" if ok
                   else "  ✗ 视频节点没读到文本节点内容"))

            # ── 用例 B：用户自己写过（meta.genPrompt）→ 不能被上游覆盖 ──
            print("\n=== 用户自己写过内容时，输入框不被覆盖 ===")
            api("PUT", f"/api/canvases/{cid}/graph", {
                "nodes": [
                    {"id": "ntext0001", "type": "text", "position": {"x": 0, "y": 200},
                     "data": {"title": "文本节点 1", "content": TEXT,
                              "width": 320, "height": 210, "meta": {"touched": True}}},
                    {"id": "nvid00001", "type": "video", "position": {"x": 460, "y": 180},
                     "data": {"title": "视频节点 1", "width": 580, "height": 326,
                              "meta": {"genPrompt": "我自己写的镜头描述"}}},
                ],
                "edges": [{"id": "e1", "source": "ntext0001", "target": "nvid00001"}],
                "viewport": {"x": 120, "y": 120, "zoom": 1},
            })
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(1800)
            box2 = pg.evaluate("""() => {
              const els = [...document.querySelectorAll('.react-flow__node')];
              const el = els.find(e => (e.innerText || '').includes('视频节点'));
              if (!el) return null;
              const r = el.getBoundingClientRect();
              return { x: r.x + r.width / 2, y: r.y + 40 };
            }""")
            if box2:
                pg.mouse.click(box2["x"], box2["y"])
                pg.wait_for_timeout(900)
            val2 = pg.evaluate(
                "() => { const t = document.querySelector('.node-composer textarea');"
                " return t ? t.value : null; }")
            print(f"  composer 内容: {val2!r}")
            keep = (val2 == "我自己写的镜头描述")
            print(("  ✓ 保留了用户自己写的内容（未被上游覆盖）" if keep
                   else f"  ✗ 用户内容被改了：{val2!r}"))
            ok = ok and keep
            b.close()
            return 0 if ok else 1
    finally:
        try:
            api("DELETE", f"/api/canvases/{cid}")
            print(f"已清理临时画布 {cid}")
        except Exception as e:  # noqa: BLE001
            print(f"清理失败: {e}")


if __name__ == "__main__":
    sys.exit(main())
