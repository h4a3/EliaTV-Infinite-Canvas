# -*- coding: utf-8 -*-
"""复现「拉锚点松手后连线丢失」。
两种情形分别测：
  A. 从节点锚点拖到**另一个节点**上松手 → 应建连线
  B. 从节点锚点拖到**空白处**松手 → 应弹出「+」添加节点菜单（此时连线不建，属设计）
每步都查 DOM 里的 edge 数量 + 后端库里是否真的落库。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = c.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

def edges_in_db(cid):
    return len(http("GET", f"/api/canvases/{cid}/graph")["edges"])

def edges_in_dom(pg):
    return pg.evaluate("()=>document.querySelectorAll('.react-flow__edge').length")

def setup():
    cv = http("POST", "/api/canvases", {"name": "_tmp_link", "ratio": "16:9"})
    cid = cv["id"]
    http("PUT", f"/api/canvases/{cid}/graph", {
        "nodes": [
            {"id": "a", "type": "text", "position": {"x": -400, "y": 0},
             "data": {"title": "文本A", "content": "文本内容A", "meta": {"touched": True},
                      "width": 300, "height": 210}},
            {"id": "b", "type": "text", "position": {"x": 200, "y": 0},
             "data": {"title": "文本B", "content": "文本内容B", "meta": {"touched": True},
                      "width": 300, "height": 210}},
            {"id": "d", "type": "text", "position": {"x": -100, "y": 420},
             "data": {"title": "文本D", "content": "文本内容D", "meta": {"touched": True},
                      "width": 300, "height": 210}},
        ],
        "edges": [], "viewport": {"x": 500, "y": 400, "zoom": 0.8}, "baseRevision": 0})
    return cid

def handle(pg, nid, kind):
    return pg.evaluate("""([id,k])=>{const h=document.querySelector(
        `.react-flow__node[data-id="${id}"] .react-flow__handle-${k}`);
      if(!h) return null; const b=h.getBoundingClientRect();
      return [b.x+b.width/2, b.y+b.height/2];}""", [nid, kind])

def center(pg, nid):
    return pg.evaluate("""(id)=>{const e=document.querySelector(
        `.react-flow__node[data-id="${id}"] .canvas-node`);
      const b=e.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""", nid)

cid = setup()
print("临时画布:", cid, "| 初始连线数(库):", edges_in_db(cid))

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)

        print("\n=== A. 拖到另一个节点上松手 ===")
        src = handle(pg, "a", "right")
        dstc = center(pg, "b")
        print("  起点锚点:", src, " 目标节点中心:", dstc)
        pg.mouse.move(src[0], src[1]); time.sleep(0.3)
        pg.mouse.down(); time.sleep(0.25)
        pg.mouse.move((src[0]+dstc[0])//2, src[1], steps=10); time.sleep(0.3)
        pg.mouse.move(dstc[0], dstc[1], steps=10); time.sleep(0.4)
        print("  拖动中 DOM edge:", edges_in_dom(pg))
        pg.mouse.up(); time.sleep(2.5)
        print("  松手后 DOM edge:", edges_in_dom(pg), "| 库里:", edges_in_db(cid))
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_link_a.png")

        print("\n=== B. 拖到空白处松手（应弹「+」菜单）===")
        src2 = handle(pg, "a", "right")
        print("  起点锚点:", src2)
        pg.mouse.move(src2[0], src2[1]); time.sleep(0.3)
        pg.mouse.down(); time.sleep(0.25)
        pg.mouse.move(src2[0]+260, src2[1]+260, steps=12); time.sleep(0.5)
        pg.mouse.up(); time.sleep(2.0)
        menu = pg.evaluate("""()=>{
          const t=document.body.innerText;
          const hasPlus = /首帧生成视频|图片生成|文本|添加/.test(t);
          const menus=[...document.querySelectorAll('div')]
            .filter(d=>d.className.includes('w-52')&&d.offsetHeight>20);
          return {textFound: hasPlus, smallMenus: menus.length,
                  titles: menus.slice(0,3).map(m=>m.innerText.replace(/\\s+/g,' ').slice(0,40))};}""")
        print("  菜单:", menu)
        print("  DOM edge:", edges_in_dom(pg), "| 库里:", edges_in_db(cid))
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_link_b.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{cid}")
    print("\n临时画布已删除")
