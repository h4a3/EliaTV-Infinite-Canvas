# -*- coding: utf-8 -*-
"""像素级验证：选中节点弹出的「对话框 .node-composer」外围那条细线是否已消失。
做法：选中文本节点 → composer 出现 → 截图 → 在 composer 上/左边缘做 1px 扫描，
再存 8x 放大图。只读不改数据。"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright
from PIL import Image

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"
OUT = "E:/EliaTV-Infinite-Canvas/tests/_hairline"

g = json.loads(urllib.request.urlopen(f"{BASE}/api/canvases/{CANVAS}/graph", timeout=60).read())
texts = [n["id"] for n in g["nodes"]
         if n["type"] == "text" and not n["id"].startswith("ghost_")][:3]
print("候选文本节点:", texts)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=3)
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)

    for nid in texts:
        info = pg.evaluate("""(id)=>{
          const el=document.querySelector('.react-flow__node[data-id="'+id+'"]');
          if(!el) return null;
          const c=el.querySelector('.canvas-node').getBoundingClientRect();
          return {card:[c.x,c.y,c.width,c.height]};}""", nid)
        if not info:
            print(f"… {nid} 不在 DOM，跳过"); continue
        L, T, W, H = info["card"]
        # 先平移到视口中心（留出下方 composer 空间）
        cx, cy = L + W / 2, T + H / 2
        if not (200 <= cx <= 1200 and 150 <= cy <= 550):
            pg.mouse.move(700, 400)
            pg.mouse.down()
            pg.mouse.move(700 + (700 - cx), 400 + (400 - cy), steps=12)
            pg.mouse.up()
            time.sleep(1.0)
        # 点击节点中心选中 → composer 出现
        pg.mouse.click(L + W / 2, T + H / 2) if False else None
        info = pg.evaluate("""(id)=>{
          const el=document.querySelector('.react-flow__node[data-id="'+id+'"]');
          const c=el.querySelector('.canvas-node').getBoundingClientRect();
          return {card:[c.x,c.y,c.width,c.height]};}""", nid)
        L, T, W, H = info["card"]
        pg.mouse.click(L + W / 2, max(20, T + H / 2))
        time.sleep(1.6)

        comp = pg.evaluate("""(id)=>{
          const el=document.querySelector('.react-flow__node[data-id="'+id+'"] .node-composer');
          if(!el) return null;
          const c=getComputedStyle(el); const b=el.getBoundingClientRect();
          return {rect:[b.x,b.y,b.width,b.height], border:c.borderTopColor+' '+c.borderTopWidth,
                  bgClip:c.backgroundClip, bg:c.backgroundColor};}""", nid)
        print(f"\n=== {nid} ===")
        if not comp:
            print("  composer 未出现（可能 touched/fromAI），跳过")
            pg.mouse.click(10, 10); time.sleep(0.6)
            continue
        print(f"  composer rect={comp['rect']}  border={comp['border']}  bgClip={comp['bgClip']}  bg={comp['bg']}")

        path = f"{OUT}_composer_{nid}.png"
        pg.screenshot(path=path)
        img = Image.open(path).convert("RGB")
        S = 3
        cx0, cy0, cw, ch = comp["rect"]
        xL, yT = int(cx0 * S), int(cy0 * S)
        xM, yM = int((cx0 + cw / 2) * S), int((cy0 + ch / 2) * S)

        def scan(desc, pts):
            vals = [img.getpixel((min(max(x,0),img.width-1), min(max(y,0),img.height-1))) for x, y in pts]
            print(f"  {desc}:")
            for d, v in zip(range(-4, 5), vals):
                print(f"    {d:+d}px  {v[0]:3d},{v[1]:3d},{v[2]:3d}")

        scan("上边缘纵向 (外→内)", [(xM, yT + d) for d in range(-4, 5)])
        scan("左边缘横向 (外→内)", [(xL + d, yM) for d in range(-4, 5)])

        # 8x 放大：左上角区域
        x0, y0 = max(0, xL - 15), max(0, yT - 15)
        x1, y1 = xL + 120, yT + 120
        c = img.crop((x0, y0, x1, y1)).resize(((x1-x0)*8, (y1-y0)*8), Image.NEAREST)
        c.save(f"{OUT}_composer_{nid}_8x.png")
        print(f"  8x: {OUT}_composer_{nid}_8x.png")

        pg.mouse.click(10, 10)
        time.sleep(0.6)

    b.close()
print("\ndone")
