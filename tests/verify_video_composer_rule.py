# -*- coding: utf-8 -*-
"""验证：视频节点选中时的 composer 显示规则。
要求（用户明确）：**有视频（fileId）的节点，选中时不显示下方对话框**；
空视频节点（无 fileId）选中时**要**显示对话框（那是新节点的唯一输入入口）。
图片节点不受此规则影响，仍为「选中即显示」。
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
vids = [f for f in files if f.get("kind") == "video"]

nodes = [
    {"id": "w_full", "type": "video", "position": {"x": 80, "y": 80},
     "data": {"title": "视频", "content": "", "fileId": vids[0]["id"], "meta": {}}},
    {"id": "w_empty", "type": "video", "position": {"x": 80, "y": 620},
     "data": {"title": "视频", "content": "", "meta": {}}},
]
cid = api("POST", "/api/canvases", {"name": "视频composer规则（可删）"})["id"]
api("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": nodes, "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 0.62},
    "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

JS = """(id) => {
  const e = document.querySelector('.react-flow__node[data-id="' + id + '"]');
  if (!e) return null;
  const card = e.querySelector('.canvas-node');
  const comp = e.querySelector('.node-composer');
  return {
    selected: e.className.toString().includes('selected'),
    hasVideo: !!e.querySelector('video'),
    hasComposer: !!comp,
    compH: comp ? Math.round(comp.getBoundingClientRect().height) : null,
    hasToolbar: !!e.querySelector('.img-toolbar'),
    cardH: card ? Math.round(card.getBoundingClientRect().height) : null,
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

    results = {}
    for nid, label in (("w_full", "有视频的节点"), ("w_empty", "空视频节点")):
        r0 = pg.evaluate("""(id)=>{const b=document.querySelector(
            '.react-flow__node[data-id="'+id+'"]').getBoundingClientRect();
          return {x:b.x+b.width/2, y:b.y+30};}""", nid)
        pg.mouse.click(r0["x"], r0["y"])
        time.sleep(1.6)
        r = pg.evaluate(JS, nid)
        results[nid] = r
        print(f"\n=== {label} {nid}")
        print(f"  选中={r['selected']}  有视频={r['hasVideo']}  卡片高={r['cardH']}")
        print(f"  下方对话框={r['hasComposer']}"
              + (f"（高 {r['compH']}px）" if r['compH'] else ""))
        print(f"  顶部功能条={r['hasToolbar']}")
        pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_vr_{nid}.png")
        pg.mouse.click(20, 950)
        time.sleep(1.0)

    b.close()

ok_full = results["w_full"]["hasComposer"] is False
ok_empty = results["w_empty"]["hasComposer"] is True
print(f"\n有视频节点选中时**不显示**对话框: {'✓' if ok_full else '✗'}")
print(f"空视频节点选中时**显示**对话框: {'✓' if ok_empty else '✗'}")
print("画布:", cid)
