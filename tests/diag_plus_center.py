# -*- coding: utf-8 -*-
"""像素级测量「＋」相对圆心的偏移，并查清是否有默认 Handle 叠在加号上。
输出：圆外接框、＋字形包围盒、两者中心差、以及重叠元素清单。
"""
import time, httpx
from playwright.sync_api import sync_playwright
from PIL import Image

BASE = "http://127.0.0.1:8100"
S = 3   # 截图放大倍率，便于像素分析
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_ctr", "ratio": "16:9"}).json()
cid = cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [{"id": "a", "type": "text", "position": {"x": 0, "y": 0},
               "data": {"title": "A", "content": "A", "meta": {"touched": True},
                        "width": 300, "height": 210,
                        "ports": {"inputs": [], "outputs": []}}}],
    "edges": [], "viewport": {"x": 600, "y": 400, "zoom": 1.0}, "baseRevision": 0}).raise_for_status()

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=S)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.0)

        z = pg.evaluate("""()=>{const q=document.querySelector('.port-zone-out');
          const r=q.querySelector('.port-probe').getBoundingClientRect();
          return [r.left+r.width/2, r.top+r.height/2];}""")
        pg.mouse.move(z[0], z[1]); time.sleep(0.9)

        info = pg.evaluate("""()=>{
          const btn=document.querySelector('.port-plus');
          const bb=btn.getBoundingClientRect();
          const svg=btn.querySelector('svg');
          const sb=svg.getBoundingClientRect();
          // 有没有别的元素叠在加号上
          const cx=bb.x+bb.width/2, cy=bb.y+bb.height/2;
          const stack=document.elementsFromPoint(cx,cy).slice(0,4).map(e=>
            e.tagName+'.'+((e.className||'').toString().split(' ')[0]||''));
          return {btn:[Math.round(bb.x),Math.round(bb.y),Math.round(bb.width),Math.round(bb.height)],
                  svg:[Math.round(sb.x),Math.round(sb.y),Math.round(sb.width),Math.round(sb.height)],
                  btnCenter:[bb.x+bb.width/2, bb.y+bb.height/2],
                  svgCenter:[sb.x+sb.width/2, sb.y+sb.height/2],
                  stackAtCenter: stack,
                  // 节点卡片边缘（会遮住圆的一半吗）
                  card: (()=>{const n=document.querySelector('.canvas-node').getBoundingClientRect();
                              return {left:Math.round(n.left), right:Math.round(n.right)};})()};
        }""")
        print("按钮 box:", info["btn"])
        print("svg   box:", info["svg"])
        print("按钮中心:", [round(v, 1) for v in info["btnCenter"]])
        print("svg  中心:", [round(v, 1) for v in info["svgCenter"]])
        print("偏移    :", [round(info["svgCenter"][0]-info["btnCenter"][0], 2),
                              round(info["svgCenter"][1]-info["btnCenter"][1], 2)])
        print("卡片边缘:", info["card"])
        print("中心点上叠的元素:", info["stackAtCenter"])

        # 像素分析：圆 vs 加号
        cx, cy = info["btnCenter"]
        clip = {"x": max(0, cx - 40), "y": max(0, cy - 40), "width": 80, "height": 80}
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_ctr.png", clip=clip)
        im = Image.open("E:/EliaTV-Infinite-Canvas/tests/_ctr.png").convert("RGB")
        W, H = im.size
        ox, oy = clip["x"], clip["y"]
        # 找白色加号字形（接近纯白）
        wx, wy = [], []
        # 找圆环（灰色描边 rgb(154,154,154) 附近）
        rx, ry = [], []
        for y in range(H):
            for x in range(W):
                r, g, bl = im.getpixel((x, y))
                if r > 225 and g > 225 and bl > 225:
                    wx.append(x); wy.append(y)
                elif 120 <= r <= 200 and abs(r-g) < 12 and abs(g-bl) < 12:
                    rx.append(x); ry.append(y)
        def ctr(xs, ys):
            if not xs: return None
            return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs)-min(xs)+1, max(ys)-min(ys)+1
        gc = ctr(wx, wy); rc = ctr(rx, ry)
        print(f"\n白色＋字形: 中心=({gc[0]:.1f},{gc[1]:.1f}) 尺寸={gc[2]}×{gc[3]}" if gc else "\n未检出＋字形")
        print(f"灰色圆环  : 中心=({rc[0]:.1f},{rc[1]:.1f}) 尺寸={rc[2]}×{rc[3]}" if rc else "未检出圆环")
        if gc and rc:
            print(f"→ ＋相对圆心偏移: ({gc[0]-rc[0]:+.1f}, {gc[1]-rc[1]:+.1f}) px")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
    print("已清理")
