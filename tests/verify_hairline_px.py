# -*- coding: utf-8 -*-
"""像素级检查：图片/视频节点卡片边缘 1px 环带里到底是什么颜色。
若有细线，环带会明显亮于/暗于画布底色。只读不改。"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright
from PIL import Image

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"
OUT = "E:/EliaTV-Infinite-Canvas/tests/_hairline"

g = json.loads(urllib.request.urlopen(f"{BASE}/api/canvases/{CANVAS}/graph", timeout=60).read())
imgs = [(n["id"], "image") for n in g["nodes"] if n["type"] == "image" and (n.get("data") or {}).get("fileId")]
vids = [(n["id"], "video") for n in g["nodes"] if n["type"] == "video" and (n.get("data") or {}).get("fileId")]
print("image:", len(imgs), "video:", len(vids))
targets = (imgs[:1] + vids[:1])

SCAN_JS = """(id) => {
  const el = document.querySelector('.react-flow__node[data-id="' + id + '"]');
  if (!el) return null;
  const card = el.querySelector('.canvas-node');
  const b = card.getBoundingClientRect();
  const r = el.getBoundingClientRect();
  return {
    card: [b.x, b.y, b.width, b.height],
    zoom: +(b.width / Math.max(1, r.width)).toFixed(3),
    canvasBg: getComputedStyle(document.querySelector('.react-flow__pane') || document.body).backgroundColor,
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=3)
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)

    for nid, typ in targets:
        info = pg.evaluate(SCAN_JS, nid)
        if not info:
            print(f"… {typ} {nid} 不在 DOM，跳过"); continue
        cx, cy = info["card"][0] + info["card"][2] / 2, info["card"][1] + info["card"][3] / 2
        if not (0 <= cx < 1400 and 0 <= cy < 900):
            # 平移画布把节点带到视口中心
            pg.mouse.move(700, 450)
            pg.mouse.down()
            pg.mouse.move(700 + (700 - cx), 450 + (450 - cy), steps=12)
            pg.mouse.up()
            time.sleep(1.2)
            info = pg.evaluate(SCAN_JS, nid)
            cx, cy = info["card"][0] + info["card"][2] / 2, info["card"][1] + info["card"][3] / 2
        tag = f"{typ}_{nid}"
        path = f"{OUT}_{tag}_px.png"
        pg.screenshot(path=path)
        img = Image.open(path).convert("RGB")
        S = 3  # device_scale_factor
        L, T, W, H = info["card"]
        y_mid = int((T + H / 2) * S)
        x_mid = int((L + W / 2) * S)
        left0 = int(L * S)

        def scan(desc, fixed, rng, axis):
            vals = []
            for d in range(-rng, rng + 1):
                x, y = (left0 + d, y_mid) if axis == "x" else (x_mid, int(T * S) + d)
                x = min(max(x, 0), img.width - 1); y = min(max(y, 0), img.height - 1)
                vals.append(img.getpixel((x, y)))
            print(f"  {desc}: " + " ".join(f"{v[0]:3d},{v[1]:3d},{v[2]:3d}" for v in vals))

        print(f"\n=== {typ} {nid} (zoom={info['zoom']}, 画布底色 {info['canvasBg']}) ===")
        print(f"  card css rect=({L:.1f},{T:.1f},{W:.1f},{H:.1f})")
        scan("卡片左边缘 横向扫描 (外→内, ±6px)", 0, 6, "x")
        scan("卡片上边缘 纵向扫描 (外→内, ±6px)", 0, 6, "y")

        # 保存放大 8 倍的左边缘条
        x0 = max(0, int(L * S) - 18); x1 = min(img.width, int(L * S) + 18)
        y0 = max(0, y_mid - 120); y1 = min(img.height, y_mid + 120)
        c = img.crop((x0, y0, x1, y1)).resize(((x1 - x0) * 8, (y1 - y0) * 8), Image.NEAREST)
        c.save(f"{OUT}_{tag}_edge8x.png")
        print(f"  8x 边缘图: {OUT}_{tag}_edge8x.png")

    b.close()
print("\ndone")
