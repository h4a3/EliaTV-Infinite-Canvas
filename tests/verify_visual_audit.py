# -*- coding: utf-8 -*-
"""视觉审计：把每种节点单独放到**互不重叠**的位置，100% 缩放逐个裁剪截图。
⚠️ 之前那张诊断画布节点间距只有 460px（缩放 0.5 后卡片互相压住），
   看起来像「卡片里有一大块空白」，其实是两个节点重叠 —— 必须隔开。
每个节点截两张：未选中 / 选中（选中才显示功能栏）。
"""
import json, time, urllib.request, sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"


def api(m, p, b=None, t=120):
    d = json.dumps(b).encode() if b is not None else None
    rq = urllib.request.Request(BASE + p, data=d,
                                headers={"Content-Type": "application/json"}, method=m)
    with urllib.request.urlopen(rq, timeout=t) as r:
        return json.loads(r.read() or b"{}")


files = api("GET", "/api/files").get("files") or []
imgs = [f for f in files if f.get("kind") == "image"]
vids = [f for f in files if f.get("kind") == "video"]
auds = [f for f in files if f.get("kind") == "audio"]

specs = [
    ("t_new",  "text",   {"title": "文本", "content": "", "meta": {}}),
    ("t_full", "text",   {"title": "文本", "content": "镜头从右下角缓缓推近，少女立于桃花树下。", "meta": {}}),
]
if imgs:
    specs.append(("i_full", "image", {"title": "图片", "content": "古风女子",
                                      "fileId": imgs[0]["id"], "meta": {},
                                      "width": 340, "height": 220}))
specs.append(("i_empty", "image", {"title": "图片", "content": "", "meta": {}}))
if vids:
    specs.append(("v_full", "video", {"title": "视频", "content": "少女回眸",
                                      "fileId": vids[0]["id"], "meta": {},
                                      "width": 340, "height": 220}))
specs.append(("v_empty", "video", {"title": "视频", "content": "", "meta": {}}))
specs.append(("a_new", "audio", {"title": "音频", "content": "", "meta": {}}))
if auds:
    specs.append(("a_full", "audio", {"title": "音频", "content": "",
                                      "fileId": auds[0]["id"], "meta": {}}))
specs.append(("s_full", "script", {"title": "脚本",
                                   "content": "场景1：桃花树下，少女回眸。",
                                   "meta": {}, "rows": [
                                       {"shot": "1", "desc": "桃花树下", "dur": "3s"},
                                       {"shot": "2", "desc": "眼神特写", "dur": "2s"}]}))

# 每行只放一个节点，纵向排开，间距给足 520px（缩放 1.0 下卡片最大 360 宽）
nodes = []
for i, (nid, typ, data) in enumerate(specs):
    nodes.append({"id": nid, "type": typ, "position": {"x": 200, "y": 120 + i * 520}, "data": data})

cid = api("POST", "/api/canvases", {"name": "视觉审计（可删）"})["id"]
api("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": nodes, "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
    "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
print("画布:", cid)

only = sys.argv[1].split(",") if len(sys.argv) > 1 else None

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{cid}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(4.5)

    for nid, _, _ in specs:
        if only and nid not in only:
            continue
        # 视口可能停在画布任意位置：先把该节点**居中**，再用元素截图，
        # 避免手算 clip 坐标（React Flow 有 transform，手算容易截到邻居）。
        def focus(n):
            pg.evaluate("""(id) => {
              const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
              const r = n.getBoundingClientRect();
              window.scrollTo(0, 0);
              const pane = document.querySelector('.react-flow__pane');
              if (pane) pane.style.transform = 'translate(0px, 0px)';
              const t = document.querySelector('.react-flow__viewport');
              if (t) t.style.transform = 'translate(0px, 0px)';
              void r;
            }""", n)

        def shoot(tag, pad_top):
            focus(nid)
            time.sleep(0.6)
            el = pg.query_selector(f'.react-flow__node[data-id="{nid}"] .canvas-node')
            if not el:
                print(f"{nid}: 找不到卡片"); return
            # ① 卡片本身（Playwright 会自动把元素滚进视口并处理裁剪）
            el.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_v_{nid}_{tag}_card.png")
            # ② 卡片 + 上方区域（功能栏/标题栏在卡片外面，元素截图拍不到）
            bb = el.bounding_box()
            vw, vh = pg.viewport_size
            x0 = max(0, min(bb["x"] - 60, vw - 40))
            y0 = max(0, min(bb["y"] - pad_top, vh - 40))
            x1 = min(vw, max(x0 + 40, bb["x"] + bb["width"] + 60))
            y1 = min(vh, max(y0 + 40, bb["y"] + bb["height"] + 60))
            pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_v_{nid}_{tag}.png",
                          clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0})

        # 未选中
        pg.mouse.click(20, 500)
        time.sleep(0.7)
        shoot("off", 150)

        # 选中
        c = pg.evaluate("""(id) => {
          const r = document.querySelector(
            `.react-flow__node[data-id="${id}"] .canvas-node`).getBoundingClientRect();
          return { x: r.x + r.width/2, y: r.y + Math.min(40, r.height/2) };
        }""", nid)
        pg.mouse.click(c["x"], c["y"])
        time.sleep(1.1)
        shoot("on", 200)
        print(f"✓ {nid} → _v_{nid}_off.png / _v_{nid}_on.png")

    b.close()
print("画布:", cid)
