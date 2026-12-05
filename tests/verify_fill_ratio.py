# -*- coding: utf-8 -*-
"""实测：图片/视频元素是否**填满**它的容器。
「填满」的充要条件：图片渲染框的比例 == 图片真实比例，且没有多余的空白区。
输出：卡片 / body / media / <img>  四层的精确 rect + 图片真实像素比。"""
import time, sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "3bf22954646b"

JS = """(id) => {
  const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
  if (!n) return null;
  const card = n.querySelector('.canvas-node');
  const cr = card.getBoundingClientRect();
  const layers = {};
  const put = (k, el) => {
    if (!el) return;
    const r = el.getBoundingClientRect();
    layers[k] = { w: Math.round(r.width), h: Math.round(r.height),
                  x: Math.round(r.x - cr.x), y: Math.round(r.y - cr.y) };
  };
  put('body', card.querySelector('.node-body'));
  put('media', card.querySelector('.node-media'));
  const img = card.querySelector('img');
  let nat = null;
  if (img) {
    nat = { w: img.naturalWidth, h: img.naturalHeight,
            ratio: img.naturalHeight ? +(img.naturalWidth / img.naturalHeight).toFixed(4) : null };
    const r = img.getBoundingClientRect();
    layers['img'] = { w: Math.round(r.width), h: Math.round(r.height),
                      x: Math.round(r.x - cr.x), y: Math.round(r.y - cr.y) };
    // 图片实际**绘制**到的区域（object-contain 会留白）→ 用它算空白
    const ir = img.naturalWidth / img.naturalHeight;
    const br = r.width / r.height;
    let dw = r.width, dh = r.height;
    if (ir > br) { dw = r.height * ir; } else { dh = r.width / ir; }
    layers['imgDrawn'] = { w: Math.round(dw), h: Math.round(dh),
                           x: Math.round(r.x - cr.x), y: Math.round(r.y - cr.y) };
    layers['imgFit'] = ir > br ? 'contain-左右留白' : (ir < br ? 'contain-上下留白' : '正好');
  }
  // 容器里其它占位块（工具栏等）
  layers['others'] = Array.from(card.querySelectorAll('.node-body > *'))
    .filter(e => !e.classList.contains('node-media'))
    .map(e => { const r = e.getBoundingClientRect();
      return { cls: e.className.toString().slice(0,34),
               w: Math.round(r.width), h: Math.round(r.height),
               y: Math.round(r.y - cr.y) }; });
  return { card: { w: Math.round(cr.width), h: Math.round(cr.height) },
           cls: card.className.toString(), nat, layers,
           ratio: (n.getAttribute('data-ratio')) };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1700, "height": 1100})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=25000)
    time.sleep(3.5)

    for nid in (sys.argv[1].split(",") if len(sys.argv) > 1 else ["i_full", "v_full"]):
        r = pg.evaluate(JS, nid)
        if not r:
            print(f"\n=== {nid} 未找到"); continue
        c = r["card"]; L = r["layers"]
        print(f"\n=== {nid}   卡片 {c['w']}x{c['h']}")
        print(f"    class = {r['cls']}")
        if r.get("nat"):
            print(f"    图片原始 = {r['nat']['w']}x{r['nat']['h']}  比例={r['nat']['ratio']}")
        for k in ("body", "media", "img", "imgDrawn"):
            if L.get(k):
                v = L[k]
                print(f"    {k:9} {v['w']:4}x{v['h']:<4} @({v['x']},{v['y']})")
        if "imgFit" in L:
            print(f"    → 填充情况: {L['imgFit']}")
            if L.get("img") and L.get("imgDrawn"):
                gapx = L["img"]["w"] - L["imgDrawn"]["w"]
                gapy = L["img"]["h"] - L["imgDrawn"]["h"]
                print(f"    → 左右各空 {gapx//2}px, 上下各空 {gapy//2}px")
        for o in L.get("others", []):
            print(f"    other {o['cls']:34} {o['w']}x{o['h']} @y={o['y']}")
    b.close()
