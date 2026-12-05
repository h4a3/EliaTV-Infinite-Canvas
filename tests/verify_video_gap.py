# -*- coding: utf-8 -*-
"""视频节点专项：把整张卡片（含卡片外区域）逐像素边界量清楚。
之前只量了 .node-body，漏掉了 body 之外、卡片边框之内的残留空白。
这次直接量卡片的 border-box 与**最后一个可见子元素**的底边。"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"
VID = "nmvb762tmhdo"

JS = """(id) => {
  const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
  const card = n.querySelector('.canvas-node');
  const cr = card.getBoundingClientRect();
  const cs = getComputedStyle(card);
  const inner = { top: cr.top + parseFloat(cs.borderTopWidth),
                  bottom: cr.bottom - parseFloat(cs.borderBottomWidth) };
  // 卡片内**所有**可见叶子元素（排除 handle / react-flow 自己的）
  const leaves = [];
  card.querySelectorAll('*').forEach(el => {
    if (el.closest('.react-flow__handle')) return;
    if (el.classList.contains('react-flow__handle')) return;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return;
    leaves.push({ cls: el.tagName.toLowerCase()+'.'+el.className.toString().split(' ').slice(0,3).join('.'),
                  top: Math.round(r.top), bottom: Math.round(r.bottom),
                  h: Math.round(r.height), w: Math.round(r.width),
                  vis: getComputedStyle(el).visibility });
  });
  // 谁是「最靠下的内容」
  const content = leaves.filter(e => e.vis !== 'hidden');
  const lowest = content.reduce((a, e) => (!a || e.bottom > a.bottom ? e : a), null);
  return {
    card: { w: Math.round(cr.width), h: Math.round(cr.height),
            innerTop: Math.round(inner.top), innerBottom: Math.round(inner.bottom),
            padB: cs.paddingBottom, radius: cs.borderRadius },
    lowest, count: content.length,
    sample: content.filter(e => e.bottom > inner.bottom - 40)
                     .map(e => ({ cls: e.cls, h: e.h, w: e.w,
                                  gapToCardBottom: Math.round(inner.bottom - e.bottom) })),
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)

    r = pg.evaluate(JS, VID)
    c = r["card"]
    print(f"卡片 {c['w']}x{c['h']}  内框 top={c['innerTop']} bottom={c['innerBottom']}  padB={c['padB']}")
    lo = r["lowest"]
    print(f"最靠下的内容: {lo['cls']}  bottom={lo['bottom']}  "
          f"→ 距卡片内框底还空 {c['innerBottom']-lo['bottom']}px")
    print("\n靠近底部的元素:")
    for s in r["sample"]:
        print(f"  {s['cls']:52} {s['w']}x{s['h']:<4} 距内框底 {s['gapToCardBottom']}px")

    # 放大截图这一块
    bb = pg.query_selector(f'.react-flow__node[data-id="{VID}"] .canvas-node').bounding_box()
    pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_vid_only.png",
                  clip={"x": max(0, bb["x"]-40), "y": max(0, bb["y"]-90),
                        "width": min(1000, bb["width"]+80), "height": bb["height"]+130})
    b.close()
print("\n截图: tests/_vid_only.png")
