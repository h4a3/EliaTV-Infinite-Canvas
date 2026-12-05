# -*- coding: utf-8 -*-
"""临时画布验证 composer 细线：新建画布 + 空文本节点 → 选中 → composer 出现 →
像素级扫描边缘。只读验证，测完删画布。"""
import time, json, urllib.request, sys
from playwright.sync_api import sync_playwright
from PIL import Image

BASE = "http://127.0.0.1:8100"
OUT = "E:/EliaTV-Infinite-Canvas/tests/_hairline"

def http(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())

c = http("POST", "/api/canvases", {"name": "_tmp_hairline", "ratio": "16:9"})
CID = c["id"]
print("临时画布:", CID)

http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [{"id": "t1", "type": "text", "position": {"x": 0, "y": 0},
               "data": {"title": "测试", "content": "", "meta": {}}}],
    "edges": [], "viewport": {"x": 500, "y": 300, "zoom": 1}, "baseRevision": 0,
})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=3)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}")
        time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(3.0)
        # 点击文本节点选中（先点空白获得焦点，再单击节点；点两下会变双击进编辑态）
        r = pg.evaluate("""()=>{const el=document.querySelector('.react-flow__node');
          const b=el.querySelector('.canvas-node').getBoundingClientRect();
          return [b.x+b.width/2, b.y+b.height/2];}""")
        pg.mouse.click(30, 700)
        time.sleep(0.5)
        pg.mouse.click(r[0], r[1])
        time.sleep(1.8)

        comp = pg.evaluate("""()=>{
          const el=document.querySelector('.node-composer');
          if(!el) return null;
          const c=getComputedStyle(el); const b=el.getBoundingClientRect();
          // 顺带把 composer 子树里所有「有可见边框」的元素列出来
          const bordered=[];
          el.querySelectorAll('*').forEach(e=>{
            const s=getComputedStyle(e);
            const w=parseFloat(s.borderTopWidth);
            if(w>0 && s.borderTopStyle!=='none' && !s.borderTopColor.startsWith('rgba(0, 0, 0, 0)'))
              bordered.push(e.className.toString().slice(0,40)+' '+s.borderTopColor);
          });
          return {rect:[b.x,b.y,b.width,b.height],
                  border:c.borderTopColor+' '+c.borderTopWidth,
                  bgClip:c.backgroundClip, bg:c.backgroundColor,
                  shadow:c.boxShadow, childBorders:bordered};}""")
        print("composer:", json.dumps(comp, ensure_ascii=False, indent=1))

        path = f"{OUT}_tmp_composer.png"
        pg.screenshot(path=path)
        img = Image.open(path).convert("RGB")
        S = 3
        cx0, cy0, cw, ch = comp["rect"]
        xM, yT = int((cx0 + cw/2)*S), int(cy0*S)
        xL, yM = int(cx0*S), int((cy0+ch/2)*S)
        print("\n上边缘纵向扫描 (外→内):")
        for d in range(-4, 5):
            print(f"  {d:+d}px  {img.getpixel((xM, yT+d))}")
        print("左边缘横向扫描 (外→内):")
        for d in range(-4, 5):
            print(f"  {d:+d}px  {img.getpixel((xL+d, yM))}")

        x0, y0 = max(0, xL-15), max(0, yT-15)
        c8 = img.crop((x0, y0, xL+120, yT+120))
        c8 = c8.resize((c8.width*8, c8.height*8), Image.NEAREST)
        c8.save(f"{OUT}_tmp_composer_8x.png")
        print("8x:", f"{OUT}_tmp_composer_8x.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
