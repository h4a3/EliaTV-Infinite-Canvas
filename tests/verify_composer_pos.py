# -*- coding: utf-8 -*-
"""实测：composer（输入框）相对卡片的位置与尺寸。
刚把 CSS 修回 `position:absolute; top:calc(100% + 6px)`，
需要确认它真的浮在卡片**下方外部**、且宽度/层级正常（没被裁、没跑偏）。
"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"

JS = """(id) => {
  const e = document.querySelector('.react-flow__node[data-id="' + id + '"]');
  if (!e) return null;
  const card = e.querySelector('.canvas-node');
  const comp = e.querySelector('.node-composer');
  if (!comp) return { card: null, composer: false };
  const cb = card.getBoundingClientRect();
  const pb = comp.getBoundingClientRect();
  const cs = getComputedStyle(comp);
  // 命中测试：composer 中心点上到底是不是 composer 自己（判断有没有被盖住/裁掉）
  const hit = document.elementFromPoint(pb.x + pb.width / 2, pb.y + pb.height / 2);
  return {
    selected: e.className.toString().includes('selected'),
    card: { w: Math.round(cb.width), h: Math.round(cb.height),
            x: Math.round(cb.x), y: Math.round(cb.y) },
    composer: {
      x: Math.round(pb.x), y: Math.round(pb.y),
      w: Math.round(pb.width), h: Math.round(pb.height),
      pos: cs.position, z: cs.zIndex,
      overflow: cs.overflow, radius: cs.borderRadius,
      bg: cs.backgroundColor,
      topOffset: Math.round(pb.y - cb.y),          // 相对卡片顶部
      gapBelowCard: Math.round(pb.y - cb.bottom),  // 距卡片底边
      widerThanCard: Math.round(pb.width - cb.width),
      hitSelf: !!(hit && hit.closest('.node-composer')),
      hitCls: hit ? hit.className.toString().slice(0, 40) : null,
      // 是否溢出视口
      offViewport: pb.y + pb.height > window.innerHeight || pb.x < 0,
      visible: pb.width > 8 && pb.height > 8,
    },
  };
}"""

g = json.loads(urllib.request.urlopen(f"{BASE}/api/canvases/{CANVAS}/graph", timeout=60).read())
targets = [(n["id"], n["type"]) for n in g["nodes"]
           if not n["id"].startswith("ghost_")
           and ((n.get("data") or {}).get("fileId") or (n.get("data") or {}).get("content"))]

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(6.0)
    # 按 0 → rf.fitView({padding:0.2, maxZoom:1})，把所有节点收进视口。
    # ⚠️ 这会把缩放降到很小（约 15%），但目的是让节点进 DOM 并可点击；
    #    后面再单独把某个节点居中看细节。
    pg.keyboard.press("0")
    time.sleep(1.5)
    print("fitView 后 DOM 节点数:", pg.evaluate("()=>document.querySelectorAll('.react-flow__node').length"))

    for nid, typ in targets[:6]:
        r0 = pg.evaluate("""(id)=>{const e=document.querySelector(
            '.react-flow__node[data-id="'+id+'"]'); if(!e)return null;
          const b=e.getBoundingClientRect();
          return {cx:b.x+b.width/2, cy:b.y+b.height/2, vw:innerWidth, vh:innerHeight};}""", nid)
        if not r0 or not (0 <= r0["cx"] < r0["vw"] and 0 <= r0["cy"] < r0["vh"]):
            print(f"… {typ} {nid} 不在视口，跳过"); continue
        pg.mouse.click(r0["cx"], r0["cy"])
        time.sleep(1.6)
        r = pg.evaluate(JS, nid)
        if not r or not r.get("composer"):
            print(f"… {typ} {nid} 没有 composer"); continue
        c = r["card"]; m = r["composer"]
        bad = []
        if not m["visible"]: bad.append("尺寸异常")
        if not m["hitSelf"]: bad.append(f"被遮挡/命中={m['hitCls']}")
        if m["offViewport"]: bad.append("溢出视口")
        mark = "✓" if not bad else "✗ " + "; ".join(bad)
        print(f"{mark}  {typ:6} {nid}")
        print(f"      卡片 {c['w']}x{c['h']} @({c['x']},{c['y']})")
        print(f"      composer {m['w']}x{m['h']} @({m['x']},{m['y']}) "
              f"pos={m['pos']} z={m['z']} 距卡片底={m['gapBelowCard']}px "
              f"比卡片宽={m['widerThanCard']}px 命中自身={m['hitSelf']}")
        pg.mouse.click(12, 12)
        time.sleep(1.0)
        pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_comp_{typ}_{nid}.png")

    b.close()
