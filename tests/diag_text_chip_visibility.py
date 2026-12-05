# -*- coding: utf-8 -*-
"""排查「图片节点连一个文本节点正常、再连一个图片节点就丢文本胶囊」。
上次只验了 ref-chip-text **存在于 DOM**（=1）就判通过 —— 这次要看**是否真的看得见**：
  · 胶囊的 rect 是否落在 .ref-track 的可视 rect 内（track 是 overflow-x:auto 滚动容器，
    宽度不够时后面的胶囊会被推到可视区外 → 元素还在，但用户看不见）
  · offsetLeft / scrollWidth / clientWidth 对比
  · 是否被父级裁剪 / 尺寸为 0
"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_vis", "ratio": "16:9"})
CID = c["id"]
# t1 文本 → i1 图片（有数据）；i2 图片（有数据）→ i1
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": -430, "y": 0},
         "data": {"title": "文本", "content": "赛博朋克风格的雨夜街道，霓虹倒映在积水里",
                  "meta": {"touched": True}, "width": 300, "height": 210}},
        {"id": "i2", "type": "image", "position": {"x": -430, "y": 280},
         "data": {"title": "第二张图", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
        {"id": "i1", "type": "image", "position": {"x": 80, "y": 100},
         "data": {"title": "目标图片", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
    ],
    "edges": [
        {"id": "e1", "source": "t1", "target": "i1", "sourceHandle": None, "targetHandle": None},
        {"id": "e2", "source": "i2", "target": "i1", "sourceHandle": None, "targetHandle": None},
    ],
    "viewport": {"x": 560, "y": 420, "zoom": 0.8}, "baseRevision": 0})

DUMP = """()=>{
  const comp=document.querySelector('.node-composer');
  if(!comp) return {err:'no composer'};
  const row=comp.querySelector('.ref-row');
  const track=row? row.querySelector('.ref-track') : null;
  const chip=comp.querySelector('.ref-chip-text');
  const all=[...comp.querySelectorAll('.ref-chip')];
  const R=e=>{if(!e) return null; const b=e.getBoundingClientRect();
    return {x:Math.round(b.x),y:Math.round(b.y),w:Math.round(b.width),h:Math.round(b.height),
            right:Math.round(b.right)};};
  const tr=track? R(track):null, cr=chip? R(chip):null;
  const visible = !!(tr&&cr&&cr.x>=tr.x-1&&cr.right<=tr.right+1&&cr.w>0);
  // elementFromPoint 命中胶囊中心 = 真的能点到
  let hitOk=null;
  if(cr){
    const el=document.elementFromPoint(cr.x+cr.w/2, cr.y+cr.h/2);
    hitOk = !!(el && el.closest('.ref-chip-text'));
  }
  return {
    hint: row?.querySelector('.ref-hint')?.textContent?.trim() || null,
    chipsInDom: all.length,
    textChips: all.filter(e=>e.className.includes('ref-chip-text')).length,
    imgChips: all.filter(e=>!e.className.includes('ref-chip-text')).length,
    trackRect: tr, chipRect: cr,
    trackScrollW: track?.scrollWidth, trackClientW: track?.clientWidth,
    trackScrollLeft: track?.scrollLeft,
    chipOffsetLeft: chip?.offsetLeft, chipOffsetWidth: chip?.offsetWidth,
    chipVisibleInTrack: visible,
    chipHitTestable: hitOk,
    chipOrder: all.map(e=>(e.className.includes('text')?'TEXT':'IMG')+':'+(e.offsetLeft)),
  };
}"""

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)

        pg.evaluate("""()=>{
          const el=document.querySelector('.react-flow__node[data-id="i1"] .node-title');
          const bb=el.getBoundingClientRect(); const x=bb.x+bb.width/2,y=bb.y+bb.height/2;
          const o={bubbles:true,cancelable:true,clientX:x,clientY:y,pointerId:1,
                   pointerType:'mouse',button:0,buttons:0,isPrimary:true,detail:2};
          el.dispatchEvent(new PointerEvent('pointerdown',{...o,buttons:1}));
          el.dispatchEvent(new PointerEvent('pointerup',o));
          el.dispatchEvent(new MouseEvent('dblclick',o));}""")
        time.sleep(2.5)

        r = pg.evaluate(DUMP)
        print("=== 文本节点 + 图片节点 同时连入目标图片节点 ===")
        for k, v in r.items():
            print(f"  {k}: {v}")
        print()
        print("  文本胶囊在 DOM 里:", "有" if r.get("textChips") else "无")
        print("  文本胶囊可见:", "✓" if r.get("chipVisibleInTrack") else "✗")
        print("  文本胶囊可点:", "✓" if r.get("chipHitTestable") else "✗")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_vis.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
