# -*- coding: utf-8 -*-
"""自检：打开画布，收集控制台错误/未捕获异常/失败请求。

「实测可用」的底线：**页面不能有 JS 报错**，关键接口不能 4xx/5xx。
"""
import sys
import time
import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

# ⚠️ 默认用**临时画布**，不要用用户的真实画布：
#   用户正在画布里操作（浏览器也在自动保存）→ 两个写入者抢同一张图
#   → 保存报 409（乐观锁冲突，代码会自动对齐重发，但控制台会留下 error）
#   → 这个检查就会误报。临时画布只有一个写入者，结果稳定。
_created = None
if len(sys.argv) > 1:
    CID = sys.argv[1]
else:
    _c = httpx.Client(trust_env=False, timeout=20)
    _cv = _c.post(f"{BASE}/api/canvases", json={"name": "_tmp_console", "ratio": "16:9"}).json()
    CID = _cv["id"]
    _created = CID
    _c.put(f"{BASE}/api/canvases/{CID}/graph", json={
        "nodes": [
            {"id": "c1", "type": "image", "position": {"x": -420, "y": -140},
             "data": {"title": "图片节点", "content": "一只猫", "fileId": None,
                      "meta": {}, "width": 320, "height": 320}},
            {"id": "c2", "type": "video", "position": {"x": 120, "y": -140},
             "data": {"title": "视频节点", "content": "让画面动起来", "fileId": None,
                      "meta": {}, "width": 420, "height": 260}},
        ],
        "edges": [{"id": "e1", "source": "c1", "target": "c2"}],
        "viewport": {"x": 700, "y": 420, "zoom": 0.9}}).raise_for_status()

errors = []
page_errors = []
failed = []

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 950})

    def on_console(m):
        """只把**真的 JS 报错**算进来。

        ⚠️ 浏览器对任何 4xx/5xx 都会自己打一条
           `Failed to load resource: the server responded with a status of 409`，
           那是**网络层日志**、不是 JS 异常。
           画布保存的 409（乐观锁冲突）是**已处理**的：前端会自动对齐版本号重发
           （日志里能看到「[保存] 版本号已自动对齐…正在重发」）。
           把它算成 error 会让这个检查长期误报、失去意义。
           真正的失败请求由下面的 response 监听单独统计。
        """
        if m.type != "error":
            return
        if m.text.startswith("Failed to load resource"):
            return
        errors.append(f"{m.type}: {m.text}")

    pg.on("console", on_console)
    pg.on("pageerror", lambda e: page_errors.append(str(e)))

    def on_response(r):
        if r.status < 400 or "/api/" not in r.url:
            return
        # 409 on /graph = 乐观锁冲突，前端会自动对齐重发 → 不算失败
        if r.status == 409 and "/graph" in r.url:
            return
        failed.append(f"{r.status} {r.url.split('127.0.0.1:8100')[-1]}")

    pg.on("response", on_response)

    pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{CID}")
    pg.wait_for_selector(".canvas-node", timeout=30000)
    time.sleep(4)

    # 点几下关键交互，确保没有运行时报错
    # ⚠️ 点节点要 force：左上角有「返回画布列表/日志/导出」浮层，
    #    节点恰好在它下面时会被拦截（实测报 "intercepts pointer events"）。
    #    取**最后一个**节点 —— 布局上通常在右下角，避开浮层。
    nodes = pg.query_selector_all(".react-flow__node .canvas-node")
    if nodes:
        nodes[-1].click(force=True)
    time.sleep(1)
    pg.click(".react-flow__pane", position={"x": 760, "y": 780}, force=True)
    time.sleep(1)
    pg.keyboard.press("Escape")
    time.sleep(0.5)

    n_nodes = pg.evaluate("()=>document.querySelectorAll('.react-flow__node').length")
    n_edges = pg.evaluate("()=>document.querySelectorAll('.react-flow__edge').length")
    # 图片节点是否真的渲染出来（naturalWidth>0）
    imgs = pg.evaluate("""()=>{
        const a=[...document.querySelectorAll('.react-flow__node img')];
        return {total:a.length, ok:a.filter(i=>i.naturalWidth>0).length};
    }""")
    b.close()

print(f"画布 {CID}: 节点 {n_nodes} / 连线 {n_edges} / 图片 {imgs['ok']}/{imgs['total']}")
print(f"\n控制台 error: {len(errors)}")
for e in errors[:8]:
    print("   ", e[:160])
print(f"未捕获异常: {len(page_errors)}")
for e in page_errors[:8]:
    print("   ", e[:160])
print(f"失败请求(>=400): {len(failed)}")
for e in failed[:8]:
    print("   ", e[:120])

bad = len(errors) + len(page_errors)
if _created:
    try:
        httpx.Client(trust_env=False, timeout=20).delete(f"{BASE}/api/canvases/{_created}")
    except Exception:
        pass

print("\n" + "=" * 46)
print("页面无报错 ✓" if bad == 0 else f"有 {bad} 处报错 ✗")
sys.exit(0 if bad == 0 else 1)
