# -*- coding: utf-8 -*-
"""实测：把每种节点都造一个出来，逐一截图，用于核对布局。
只读截图，不改任何东西。"""
import json, time, urllib.request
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
print("素材：图片", len(imgs), "视频", len(vids))

nodes = []
# 1 文本节点（引导态，无内容）
nodes.append({"id": "t_new", "type": "text", "position": {"x": 40, "y": 40},
              "data": {"title": "文本", "content": "", "meta": {}}})
# 2 文本节点（有内容）
nodes.append({"id": "t_full", "type": "text", "position": {"x": 440, "y": 40},
              "data": {"title": "文本", "content": "镜头从右下角缓缓推近，少女立于桃花树下，衣袂随风轻摆。",
                        "meta": {}}})
# 3 图片节点（有图）
if imgs:
    nodes.append({"id": "i_full", "type": "image", "position": {"x": 40, "y": 400},
                  "data": {"title": "图片", "content": "古风女子",
                           "fileId": imgs[0]["id"], "meta": {}, "width": 340, "height": 220}})
# 4 图片节点（空）
nodes.append({"id": "i_empty", "type": "image", "position": {"x": 460, "y": 400},
              "data": {"title": "图片", "content": "", "meta": {}}})
# 5 视频节点（有视频）
if vids:
    nodes.append({"id": "v_full", "type": "video", "position": {"x": 40, "y": 760},
                  "data": {"title": "视频", "content": "少女回眸", "fileId": vids[0]["id"],
                           "meta": {}, "width": 340, "height": 220}})
# 6 视频节点（空）
nodes.append({"id": "v_empty", "type": "video", "position": {"x": 460, "y": 760},
              "data": {"title": "视频", "content": "", "meta": {}}})

cid = api("POST", "/api/canvases", {"name": "布局实测（可删）"})["id"]
api("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": nodes, "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 0.62},
    "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
print("画布:", cid)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1600, "height": 1050})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{cid}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=25000)
    time.sleep(4.0)

    # 量每个节点的关键盒子
    JS = """() => {
      const out = [];
      document.querySelectorAll('.react-flow__node').forEach(n => {
        const id = n.getAttribute('data-id');
        const card = n.querySelector('.canvas-node');
        if (!card) { out.push({id, card:false}); return; }
        const cs = getComputedStyle(card);
        const r = card.getBoundingClientRect();
        const info = {id, card:true,
          w:Math.round(r.width), h:Math.round(r.height),
          pad:cs.padding, radius:cs.borderRadius,
          display:cs.display, overflow:cs.overflow};
        // 记录内部各块的位置关系
        info.parts = [];
        card.querySelectorAll(':scope > *, .node-title, .node-body, .node-media, .node-composer, .node-toolbar, .img-toolbar, .vid-toolbar').forEach(el=>{
          const rr = el.getBoundingClientRect();
          info.parts.push({cls: el.className.toString().slice(0,46),
            x:Math.round(rr.x-r.x), y:Math.round(rr.y-r.y),
            w:Math.round(rr.width), h:Math.round(rr.height)});
        });
        out.push(info);
      });
      return out;
    }"""
    res = pg.evaluate(JS)
    for r in res:
        print("\n===", r.get("id"), f'{r.get("w")}x{r.get("h")}',
              "pad=" + r.get("pad"), "radius=" + r.get("radius"))
        for pt in r.get("parts", []):
            print(f'    {pt["cls"]:48} x={pt["x"]:5} y={pt["y"]:5} {pt["w"]}x{pt["h"]}')

    pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_lay_all.png")
    b.close()

print("\n截图: tests/_lay_all.png")
print("画布 id:", cid, "（看完可删）")
