# -*- coding: utf-8 -*-
"""实测：逐个节点 100% 放大截图 + 精确量工具栏/标题栏的坐标。
用于定位「标题栏/功能栏位置不对」到底错在哪几个像素。"""
import json, time, urllib.request, sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "3bf22954646b"
NODES = sys.argv[1].split(",") if len(sys.argv) > 1 else \
    ["i_full", "v_full", "t_full", "t_new", "i_empty", "v_empty"]

JS = """(id) => {
  const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
  if (!n) return null;
  const card = n.querySelector('.canvas-node');
  const cr = card.getBoundingClientRect();
  const rel = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return { cls: el.className.toString().slice(0, 40),
      x: Math.round(r.x - cr.x), y: Math.round(r.y - cr.y),
      w: Math.round(r.width), h: Math.round(r.height),
      pos: cs.position, top: cs.top, bottom: cs.bottom, text: (el.innerText||'').trim().slice(0,26) };
  };
  const out = { card: { w: Math.round(cr.width), h: Math.round(cr.height),
                        cls: card.className.toString() } };
  // 卡片上边为 0，下面所有 y 相对卡片上边；负数 = 在卡片外面
  for (const sel of ['.node-title', '.img-toolbar', '.edit-toolbar', '.vid-toolbar',
                     '.node-media', '.node-body', '.node-composer', '.ref-row',
                     '.param-panel', '.tool-row', '.node-toolbar']) {
    const els = card.querySelectorAll(sel);
    if (els.length) out[sel] = Array.from(els).map(rel);
  }
  return out;
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1700, "height": 1100})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=25000)
    time.sleep(2.5)

    # 缩放到 100%，并把视口挪到节点上方，让工具栏（卡片外）也能进画面
    pg.evaluate("""() => {
      const rf = document.querySelector('.react-flow__renderer');
      rf.style.transform = 'none';
    }""")

    for nid in NODES:
        r = pg.evaluate(JS, nid)
        if not r:
            print(f"\n=== {nid}: 未找到")
            continue
        print(f"\n=== {nid}  卡片 {r['card']['w']}x{r['card']['h']}  [{r['card']['cls']}]")
        for k, v in r.items():
            if k == "card" or not isinstance(v, list):
                continue
            for e in v:
                print(f"  {k:16} x={e['x']:5} y={e['y']:5} {e['w']:4}x{e['h']:<4} "
                      f"{e['pos']:8} text={e['text']!r}")

        # 裁剪截图：以卡片为中心，上方留 160px（容工具栏+标题），下方留 80px
        box = pg.evaluate("""(id) => {
          const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
          const card = n.querySelector('.canvas-node');
          const r = card.getBoundingClientRect();
          return { x: r.x - 60, y: r.y - 170, width: r.width + 120, height: r.height + 250 };
        }""", nid)
        pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_n_{nid}.png", clip=box)

    b.close()
print("\n截图: tests/_n_<id>.png")
