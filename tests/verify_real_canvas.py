# -*- coding: utf-8 -*-
"""在**用户真实画布**上量布局（不再用我自己造的测试数据）。
只读：不 PUT、不改任何东西。"""
import time, sys, json, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"

JS = """(ids) => {
  const out = [];
  ids.forEach(id => {
    const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
    if (!n) { out.push({id, missing:true}); return; }
    const card = n.querySelector('.canvas-node');
    if (!card) { out.push({id, nocard:true}); return; }
    const cr = card.getBoundingClientRect();
    const rec = {id, cw:Math.round(cr.width), ch:Math.round(cr.height), issues:[], boxes:[]};
    const R = el => { const r = el.getBoundingClientRect();
      return {w:Math.round(r.width), h:Math.round(r.height),
              x:Math.round(r.x-cr.x), y:Math.round(r.y-cr.y)}; };
    card.querySelectorAll(':scope > *, .node-body, .node-media, .node-composer, .img-toolbar, .edit-toolbar, .node-empty')
      .forEach(el => rec.boxes.push(Object.assign(
        {cls: el.tagName.toLowerCase()+'.'+el.className.toString().split(' ').slice(0,2).join('.')}, R(el))));
    const img = card.querySelector('img');
    if (img && img.naturalWidth) {
      const ir = img.naturalWidth/img.naturalHeight;
      const mr = R(img);
      const br = mr.w/mr.h;
      let dw=mr.w, dh=mr.h;
      if (ir > br) dw = mr.h*ir; else dh = mr.w/ir;
      rec.imgFit = ir>br?'左右留白':(ir<br?'上下留白':'正好');
      rec.imgGap = {x:(mr.w-dw)/2, y:(mr.h-dh)/2};
      rec.nat = `${img.naturalWidth}x${img.naturalHeight}`;
    }
    const body = card.querySelector('.node-body');
    if (body) { const br = R(body);
      if (br.y+br.h < rec.ch-3) rec.issues.push(`body 底部到 ${br.y+br.h}，卡片底 ${rec.ch} → 底部空 ${rec.ch-(br.y+br.h)}px`);
      if (br.y+br.h > rec.ch+3) rec.issues.push(`body 溢出卡片 ${br.y+br.h-rec.ch}px`);
      if (body.scrollHeight > body.clientHeight+3)
        rec.issues.push(`body 内容溢出 ${body.scrollHeight-body.clientHeight}px（可能裁切）`);
    }
    const t = card.querySelector('.node-title');
    if (t) { const tr = R(t);
      if (tr.w < rec.cw-8) rec.issues.push(`标题栏宽 ${tr.w} < 卡片 ${rec.cw}`);
      if (t.scrollWidth > t.clientWidth+2) rec.issues.push(`标题文字被裁（${t.scrollWidth}>${t.clientWidth}）`);
    }
    out.push(rec);
  });
  return out;
}"""

# 先从 API 拿到所有「有内容」的节点 id（排除 ghost_）
g = json.loads(urllib.request.urlopen(f"{BASE}/api/canvases/{CANVAS}/graph", timeout=60).read())
real = [n["id"] for n in g.get("nodes", [])
        if not n["id"].startswith("ghost_") and (n.get("data") or {}).get("fileId")]
print("有媒体的真实节点:", len(real), real)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)
    res = pg.evaluate(JS, real)
    for r in res:
        if r.get("missing") or r.get("nocard"):
            print(f"\n=== {r['id']}: {r.get('missing') and '节点不在DOM' or '无卡片'}"); continue
        print(f"\n=== {r['id']}  卡片 {r['cw']}x{r['ch']}")
        if r.get("nat"): print(f"    图片原始 {r['nat']}  填充={r['imgFit']} 左右空{r['imgGap']['x']:.0f} 上下空{r['imgGap']['y']:.0f}")
        for bx in r["boxes"]:
            if bx["cls"].startswith("div.react-flow"): continue
            print(f"    {bx['cls']:36} {bx['w']:4}x{bx['h']:<4} @({bx['x']},{bx['y']})")
        print("    " + ("⚠ " + " | ".join(r["issues"]) if r["issues"] else "✓ 无异常"))
    pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_real_canvas.png")
    b.close()
print("\n整屏: tests/_real_canvas.png")
