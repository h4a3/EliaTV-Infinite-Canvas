# -*- coding: utf-8 -*-
"""验证：视频节点发给豆包的提示词**不会把上游文本发两遍**。

用户实测报的问题：视频节点生成时，提示词重复上传了两遍。
根因是「上游文本 + 输入框内容」直接拼接，而输入框本来就被自动填入了上游内容 →
用户只改一个字，两段就重复了。

这里**拦截 `/api/generate/video`** 拿到真实请求体（不真提交、不消耗豆包额度），
覆盖三种情况：
  1. 输入框 = 自动带入的上游原文（没改）      → 只一份
  2. 输入框 = 上游原文 + 用户补的几个字        → 只一份（不重复）
  3. 输入框 = 用户完全重写（不含上游）         → 上游 + 自己写的，两段都在
"""
import json
import pathlib
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
UPSTREAM = "一只橘猫在窗台上伸懒腰"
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


def set_graph(pg, cid, own_prompt):
    pg.goto("about:blank")
    pg.wait_for_timeout(1000)
    api("PUT", f"/api/canvases/{cid}/graph", {
        "nodes": [
            {"id": "ntext1", "type": "text", "position": {"x": 60, "y": 120},
             "data": {"title": "文本节点 1", "content": UPSTREAM,
                      "width": 320, "height": 210, "meta": {"touched": True}}},
            {"id": "nvid1", "type": "video", "position": {"x": 440, "y": 90},
             "data": {"title": "视频节点 1", "width": 580, "height": 326,
                      "meta": {"genPrompt": own_prompt}}},
        ],
        "edges": [{"id": "e1", "source": "ntext1", "target": "nvid1"}],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
    })
    pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
    pg.wait_for_selector(".react-flow__node", timeout=20000)
    pg.wait_for_timeout(1600)


def send_and_capture(pg, captured):
    """选中视频节点 → 点 composer 的发送键 → 返回这次请求体里的 prompt。"""
    pos = pg.evaluate("""() => {
      const els = [...document.querySelectorAll('.react-flow__node')];
      const el = els.find(e => (e.innerText || '').includes('视频节点'));
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: r.x + r.width / 2, y: r.y + 40 };
    }""")
    if not pos:
        return None
    pg.mouse.click(pos["x"], pos["y"])
    pg.wait_for_timeout(900)
    btn = pg.query_selector(".composer-send")
    if not btn:
        return None
    b = btn.bounding_box()
    vp = pg.viewport_size
    if not b or b["y"] < 0 or b["y"] + b["height"] > vp["height"]:
        return None
    before = len(captured)
    pg.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    for _ in range(15):
        pg.wait_for_timeout(300)
        if len(captured) > before:
            break
    return captured[-1].get("prompt") if len(captured) > before else None


def main():
    cid = api("POST", "/api/canvases", {"name": "__prompt_once__"})["id"]
    print(f"临时画布 {cid}  上游文本 = 「{UPSTREAM}」")
    captured = []
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 950})

            def handle(route):
                try:
                    captured.append(json.loads(route.request.post_data or "{}"))
                except Exception:  # noqa: BLE001
                    captured.append({})
                route.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"ok": True, "task_id": "mocktask"}))

            pg.route("**/api/generate/video", handle)

            cases = [
                ("① 输入框 = 自动带入的原文（没改）", UPSTREAM, 1, 0),
                ("② 输入框 = 原文 + 用户补的字", f"{UPSTREAM}，镜头缓慢推近", 1, 0),
                ("③ 输入框 = 完全重写（不含上游）", "雨夜的霓虹街头，镜头平移", 1, 1),
            ]
            for i, (label, own, _want_up, want_own) in enumerate(cases):
                print(f"\n=== {label} ===")
                set_graph(pg, cid, own)
                got = send_and_capture(pg, captured)
                check("拿到发送内容", bool(got), (got or "")[:80])
                if not got:
                    continue
                times = got.count(UPSTREAM)
                check("上游文本只出现 1 次（没有重复上传）", times == 1, f"{times} 次")
                if want_own:
                    check("用户重写的内容也在里面", "雨夜的霓虹街头" in got, got[:80])
                check("没有把同一段拼成两行", got.count("\n\n") <= 1,
                      got.count("\n\n"))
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
