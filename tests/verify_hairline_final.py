# -*- coding: utf-8 -*-
"""验证：图片/视频节点 + 其下方「对话框（.node-composer）」外围那条细线是否还在。

口径：
  1) 读 .node-composer / .canvas-node / .img-toolbar 的 computed border-color、border-width、
     background-color、background-clip、box-shadow；
  2) 对节点区域做 deviceScaleFactor=3 的高清截图，裁出「卡片上边缘」和
     「composer 上边缘 / 左右边缘」各一条 1px 量级的放大条，肉眼可判有没有亮线；
  3) 只读取，不 PUT、不改数据。
"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright
from PIL import Image

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"
OUT = "E:/EliaTV-Infinite-Canvas/tests/_hairline"

STYLE_JS = """(sel) => {
  const e = document.querySelector(sel);
  if (!e) return null;
  const c = getComputedStyle(e);
  const b = e.getBoundingClientRect();
  return {
    rect: [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)],
    borderColor: c.borderTopColor + ' / ' + c.borderRightColor,
    borderWidth: c.borderTopWidth,
    borderStyle: c.borderTopStyle,
    bg: c.backgroundColor,
    bgClip: c.backgroundClip,
    shadow: c.boxShadow,
    radius: c.borderTopLeftRadius,
  };
}"""

g = json.loads(urllib.request.urlopen(f"{BASE}/api/canvases/{CANVAS}/graph", timeout=60).read())
targets = [(n["id"], n["type"]) for n in g["nodes"]
           if not n["id"].startswith("ghost_") and (n.get("data") or {}).get("fileId")][:2]
print("目标节点:", targets)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=3)
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)

    for nid, typ in targets:
        ok = pg.evaluate("(id)=>!!document.querySelector('.react-flow__node[data-id=\"'+id+'\"]')", nid)
        if not ok:
            print(f"… {typ} {nid} 不在 DOM，跳过"); continue
        # 居中到视口
        pg.evaluate("""(id)=>{
          const el=document.querySelector('.react-flow__node[data-id="'+id+'"]');
          const b=el.getBoundingClientRect();
          window.__cx=b.x+b.width/2; window.__cy=b.y+b.height/2;}""", nid)
        r = pg.evaluate("()=>({cx:window.__cx, cy:window.__cy})")
        pg.mouse.click(r["cx"], r["cy"])
        time.sleep(1.8)

        card = pg.evaluate(STYLE_JS, f'.react-flow__node[data-id="{nid}"] .canvas-node')
        comp = pg.evaluate(STYLE_JS, f'.react-flow__node[data-id="{nid}"] .node-composer')
        bar = pg.evaluate(STYLE_JS, f'.react-flow__node[data-id="{nid}"] .img-toolbar')
        print(f"\n=== {typ} {nid} ===")
        for name, v in (("卡片 .canvas-node", card), ("对话框 .node-composer", comp), ("功能条 .img-toolbar", bar)):
            if not v:
                print(f"  {name}: （不存在）"); continue
            print(f"  {name}:")
            print(f"    rect={v['rect']}  border={v['borderWidth']} {v['borderStyle']} {v['borderColor']}")
            print(f"    bg={v['bg']}  bgClip={v['bgClip']}  radius={v['radius']}")
            print(f"    shadow={v['shadow']}")

        box = pg.evaluate("""(id)=>{
          const el=document.querySelector('.react-flow__node[data-id="'+id+'"]');
          const c=el.querySelector('.canvas-node');
          const cp=el.querySelector('.node-composer');
          const cb=c.getBoundingClientRect();
          const pb=cp?cp.getBoundingClientRect():null;
          return {card:[cb.x,cb.y,cb.width,cb.height],
                  comp: pb?[pb.x,pb.y,pb.width,pb.height]:null};}""", nid)
        tag = f"{typ}_{nid}"
        pg.screenshot(path=f"{OUT}_{tag}_full.png")

        # 放大裁切：卡片上边缘 + composer 上边缘
        cx, cy, cw, ch = box["card"]
        img = Image.open(f"{OUT}_{tag}_full.png")
        def crop(x, y, w, h, name):
            x0 = max(0, int((x - 6) * 3)); y0 = max(0, int((y - 6) * 3))
            x1 = min(img.width, int((x + w + 6) * 3)); y1 = min(img.height, int((y + h + 6) * 3))
            if x1 <= x0 or y1 <= y0: return
            c = img.crop((x0, y0, x1, y1))
            c = c.resize((c.width * 2, c.height * 2), Image.NEAREST)
            c.save(f"{OUT}_{tag}_{name}.png")
        crop(cx, cy, cw, 40, "top_edge")
        if box["comp"]:
            px, py, pw, ph = box["comp"]
            crop(px, py, pw, 40, "comp_top")
            crop(px, py + ph / 2, 40, 60, "comp_left")
        print(f"  截图: {OUT}_{tag}_*.png")

        pg.mouse.click(10, 10)
        time.sleep(0.8)

    b.close()
print("\ndone")
