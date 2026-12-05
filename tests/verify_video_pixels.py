# -*- coding: utf-8 -*-
"""逐像素检查视频节点底部：沿卡片中线从下往上扫，看最后多少像素是「卡片底色」。
⚠️ 之前用 getBoundingClientRect 量到 0px 间隙，但截图里明明有白条 ——
   说明那条白条**不是元素高度问题**，而是 <video> 元素自己的绘制区域
   （object-contain 让画面居中，上下留出 letterbox 空白，元素本身却是满高的）。
   所以必须扫像素，不能只量盒子。"""
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"
VID = "nmvb762tmhdo"

JS = """(id) => {
  const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
  const card = n.querySelector('.canvas-node');
  const cr = card.getBoundingClientRect();
  const v = card.querySelector('video');
  const vr = v.getBoundingClientRect();
  const cs = getComputedStyle(card);
  return {
    card: { x: cr.x, y: cr.y, w: cr.width, h: cr.height,
            bg: cs.backgroundColor, radius: cs.borderRadius,
            border: cs.borderTopWidth },
    video: { x: vr.x, y: vr.y, w: vr.width, h: vr.height,
             vw: v.videoWidth, vh: v.videoHeight,
             objFit: getComputedStyle(v).objectFit,
             readyState: v.readyState, err: v.error ? v.error.code : null,
             src: (v.currentSrc||'').slice(-60) },
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.5)

    r = pg.evaluate(JS, VID)
    print("卡片:", r["card"])
    print("视频:", r["video"])

    # 用 canvas 扫像素：沿中线，从卡片底部往上 60px，每 2px 取一次颜色
    scan = pg.evaluate("""(id) => {
      const n = document.querySelector(`.react-flow__node[data-id="${id}"]`);
      const card = n.querySelector('.canvas-node');
      const cr = card.getBoundingClientRect();
      const H = 70, W = 40;
      const dpr = window.devicePixelRatio || 1;
      const sx = Math.round((cr.x + cr.width/2 - W/2) * dpr);
      const sy = Math.round((cr.bottom - H) * dpr);
      // html2canvas 不需要，直接用 elementFromPoint 拿不到颜色 → 用截图
      return null;
    }""", VID)

    # Playwright 截图 → PIL 扫像素（更可靠）
    bb = pg.query_selector(f'.react-flow__node[data-id="{VID}"] .canvas-node').bounding_box()
    pad = 60
    shot = pg.screenshot(clip={"x": max(0, bb["x"]-pad), "y": max(0, bb["y"]-pad),
                               "width": bb["width"]+pad*2, "height": bb["height"]+pad*2})
    open("E:/EliaTV-Infinite-Canvas/tests/_vid_scan.png", "wb").write(shot)
    print("\n已存 _vid_scan.png（含卡片四周 60px 边距）")
    print(f"卡片屏幕坐标: x={bb['x']:.0f} y={bb['y']:.0f} w={bb['width']:.0f} h={bb['height']:.0f}")
    b.close()

# PIL 扫像素
from PIL import Image
im = Image.open("E:/EliaTV-Infinite-Canvas/tests/_vid_scan.png").convert("RGB")
W, H = im.size
pad = 60
print(f"\n扫描图 {W}x{H}，沿中线往上扫：")
# 卡片在扫描图里的位置：左 pad，上 pad
cx = pad + int(r["card"]["w"] / 2)
print(f"  中线 x={cx}")
for row in range(H - pad - 1, max(H - pad - 90, 0), -3):
    px = im.getpixel((cx, row))
    # 相对卡片底边的距离
    d = (H - pad) - row
    tag = ""
    if d <= 0:
        tag = "← 卡片内"
    print(f"  距卡片底 {d:4d}px  y={row:4d}  rgb={px}")
