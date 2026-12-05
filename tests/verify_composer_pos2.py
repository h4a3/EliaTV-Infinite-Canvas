# -*- coding: utf-8 -*-
"""composer 位置实测：用**自建的小画布**（3 个节点都在视口内），
避开真实画布「节点散落在 y=2000 之外」导致的坐标问题。
验证点：composer 浮在卡片**下方外部**、不被遮、不撑高卡片。
"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"


def api(m, p, b=None):
    d = json.dumps(b).encode() if b is not None else None
    rq = urllib.request.Request(BASE + p, data=d,
                                headers={"Content-Type": "application/json"}, method=m)
    with urllib.request.urlopen(rq, timeout=120) as r:
        return json.loads(r.read() or b"{}")


files = api("GET", "/api/files").get("files") or []
imgs = [f for f in files if f.get("kind") == "image"]
vids = [f for f in files if f.get("kind") == "video"]

nodes = [
    {"id": "p1", "type": "image", "position": {"x": 80, "y": 80},
     "data": {"title": "图片", "content": "", "fileId": imgs[0]["id"], "meta": {}}},
    {"id": "p2", "type": "video", "position": {"x": 80, "y": 560},
     "data": {"title": "视频", "content": "", "fileId": vids[0]["id"], "meta": {}}},
    {"id": "p3", "type": "text", "position": {"x": 700, "y": 80},
     "data": {"title": "文本", "content": "镜头推近，少女回眸。", "meta": {}}},
]
cid = api("POST", "/api/canvases", {"name": "composer位置验证（可删）"})["id"]
api("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": nodes, "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
    "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

JS = """(id) => {
  const e = document.querySelector('.react-flow__node[data-id="' + id + '"]');
  if (!e) return null;
  const card = e.querySelector('.canvas-node');
  const comp = e.querySelector('.node-composer');
  const cb = card.getBoundingClientRect();
  if (!comp) return { hasComposer: false, card: { w: Math.round(cb.width), h: Math.round(cb.height) } };
  const pb = comp.getBoundingClientRect();
  const cs = getComputedStyle(comp);
  const hit = document.elementFromPoint(pb.x + pb.width / 2, pb.y + pb.height / 2);
  return {
    hasComposer: true,
    card: { w: Math.round(cb.width), h: Math.round(cb.height), y: Math.round(cb.y) },
    pos: cs.position, z: cs.zIndex,
    w: Math.round(pb.width), h: Math.round(pb.height),
    gapBelowCard: Math.round(pb.y - cb.bottom),
    widerThanCard: Math.round(pb.width - cb.width),
    hitSelf: !!(hit && hit.closest('.node-composer')),
    hitCls: hit ? hit.className.toString().slice(0, 36) : null,
    overflowRight: Math.round(pb.right - window.innerWidth),
    overflowBottom: Math.round(pb.bottom - window.innerHeight),
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{cid}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)

    for nid in ["p1", "p2", "p3"]:
        off = pg.evaluate(JS, nid)
        r0 = pg.evaluate("""(id)=>{const b=document.querySelector(
            '.react-flow__node[data-id="'+id+'"]').getBoundingClientRect();
          return {cx:b.x+b.width/2, cy:b.y+30};}""", nid)
        pg.mouse.click(r0["cx"], r0["cy"])
        time.sleep(1.6)
        on = pg.evaluate(JS, nid)
        print(f"\n=== {nid}")
        print(f"  卡片 {off['card']['w']}x{off['card']['h']} → {on['card']['w']}x{on['card']['h']}")
        if on["hasComposer"]:
            print(f"  composer {on['w']}x{on['h']}  pos={on['pos']} z={on['z']}")
            print(f"  距卡片底 {on['gapBelowCard']}px  比卡片宽 {on['widerThanCard']}px")
            print(f"  命中自身={on['hitSelf']} ({on['hitCls']})")
            print(f"  超出右边界={on['overflowRight']}px 超出下边界={on['overflowBottom']}px")
        else:
            print("  无 composer")
        pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_cp_{nid}.png")
        pg.mouse.click(20, 950)
        time.sleep(1.0)

    b.close()
print("\n画布:", cid)
