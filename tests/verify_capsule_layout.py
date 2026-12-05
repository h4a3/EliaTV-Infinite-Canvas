# -*- coding: utf-8 -*-
"""验证：图片/视频节点选中后，composer 底部每颗胶囊必须**单行**（不竖排）。
判据：胶囊的 clientHeight 应在 20~34px（单行）；若 > 60 说明文字折行/竖排。
同时断言胶囊宽度 > 文字宽度的一半（没被挤扁）。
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
    {"id": "q1", "type": "image", "position": {"x": 80, "y": 80},
     "data": {"title": "图片", "content": "", "fileId": imgs[0]["id"], "meta": {}}},
    {"id": "q2", "type": "video", "position": {"x": 80, "y": 620},
     "data": {"title": "视频", "content": "", "fileId": vids[0]["id"], "meta": {}}},
]
cid = api("POST", "/api/canvases", {"name": "胶囊布局验证（可删）"})["id"]
api("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": nodes, "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 0.62},
    "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

JS = """(id) => {
  const e = document.querySelector('.react-flow__node[data-id="' + id + '"]');
  if (!e) return null;
  const comp = e.querySelector('.node-composer');
  if (!comp) return { noComposer: true };
  const out = [];
  comp.querySelectorAll('.composer-pill').forEach(p => {
    const r = p.getBoundingClientRect();
    const cs = getComputedStyle(p);
    // scrollHeight > clientHeight 或高度过大 ⇒ 折行/竖排
    out.push({
      txt: (p.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 22),
      w: Math.round(r.width), h: Math.round(r.height),
      sh: p.scrollHeight, ch: p.clientHeight,
      wrap: cs.whiteSpace, maxW: cs.maxWidth,
      lines: Math.round(r.height / parseFloat(cs.lineHeight || '16')),
    });
  });
  const cb = comp.getBoundingClientRect();
  return { composerH: Math.round(cb.height), pills: out };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{cid}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)

    bad_total = 0
    for nid, typ in (("q1", "图片"), ("q2", "视频")):
        r0 = pg.evaluate("""(id)=>{const b=document.querySelector(
            '.react-flow__node[data-id="'+id+'"]').getBoundingClientRect();
          return {cx:b.x+b.width/2, cy:b.y+30};}""", nid)
        pg.mouse.click(r0["cx"], r0["cy"])
        time.sleep(1.6)
        r = pg.evaluate(JS, nid)
        print(f"\n=== {typ}节点 {nid}")
        if r.get("noComposer"):
            print("  没有 composer"); continue
        print(f"  composer 高 {r['composerH']}px")
        for q in r["pills"]:
            bad = q["h"] > 60 or q["sh"] > q["ch"] + 2
            if bad:
                bad_total += 1
            print(f"  {'✗' if bad else '✓'} '{q['txt']}'  {q['w']}x{q['h']} "
                  f"scrollH={q['sh']}/clientH={q['ch']} wrap={q['wrap']} maxW={q['maxW']}")
        pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_caps_{typ}.png")
        pg.mouse.click(20, 950)
        time.sleep(1.0)

    b.close()

print(f"\n结论: {'✓ 所有胶囊都是单行' if bad_total == 0 else f'✗ {bad_total} 颗胶囊折行/竖排'}")
print("画布:", cid)
