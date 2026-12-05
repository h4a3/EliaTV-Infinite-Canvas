# -*- coding: utf-8 -*-
"""对话框细线终极排查：
临时画布上分别造 text / image 节点 → 把各自的 composer 叫出来 →
1) 列出 composer 子树里**每一个有可见描边**的元素（含 class / border / bg）
2) 逐层扫描对话框上下左右边缘像素，看线到底画在哪一层
测完删画布。
"""
import time, json, urllib.request, sqlite3
from playwright.sync_api import sync_playwright
from PIL import Image

BASE = "http://127.0.0.1:8100"
OUT = "E:/EliaTV-Infinite-Canvas/tests/_hair"

import httpx

_cli = httpx.Client(trust_env=False, timeout=60)   # 直连本地，别走系统代理

def http(method, path, body=None):
    r = _cli.request(method, BASE + path, json=body)
    r.raise_for_status()
    return r.json()

# 借一张现成的图片 file_id
con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
row = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()
FID = row[0] if row else None
print("借用 fileId:", FID)

c = http("POST", "/api/canvases", {"name": "_tmp_line", "ratio": "16:9"})
CID = c["id"]
nodes = [{"id": "t1", "type": "text", "position": {"x": 0, "y": -260},
          "data": {"title": "文本", "content": "", "meta": {}, "width": 320, "height": 210}},
         {"id": "i1", "type": "image", "position": {"x": 0, "y": 0},
          "data": {"title": "图片", "content": "", "meta": {}, "fileId": FID,
                   "width": 320, "height": 180}}]
http("PUT", f"/api/canvases/{CID}/graph",
     {"nodes": nodes, "edges": [], "viewport": {"x": 400, "y": 300, "zoom": 1},
      "baseRevision": 0})

DUMP = """()=>{
  const out = [];
  const scan = (root, path) => {
    root.querySelectorAll('*').forEach(e=>{
      const s = getComputedStyle(e);
      const w = parseFloat(s.borderTopWidth)||0;
      const hasBorder = w>0 && s.borderTopStyle!=='none'
        && !/rgba\\(0, 0, 0, 0\\)|transparent/.test(s.borderTopColor);
      const ring = s.boxShadow && s.boxShadow!=='none';
      if (hasBorder || ring) {
        out.push({
          path, cls: (e.className.toString()||e.tagName).slice(0,52),
          bw: s.borderTopWidth, bc: s.borderTopColor,
          bg: s.backgroundColor, bgClip: s.backgroundClip,
          shadow: s.boxShadow.slice(0,60),
        });
      }
    });
  };
  const comp = document.querySelector('.node-composer');
  if (comp) {
    const cs = getComputedStyle(comp);
    const b = comp.getBoundingClientRect();
    out.unshift({path:'SELF', cls:'.node-composer',
      bw: cs.borderTopWidth, bc: cs.borderTopColor, bg: cs.backgroundColor,
      bgClip: cs.backgroundClip, shadow: cs.boxShadow.slice(0,60),
      rect:[Math.round(b.x),Math.round(b.y),Math.round(b.width),Math.round(b.height)]});
    scan(comp, 'IN');
  }
  const card = document.querySelector('.react-flow__node.selected .canvas-node')
    || document.querySelector('.canvas-node');
  if (card) {
    const cs = getComputedStyle(card);
    out.unshift({path:'CARD', cls:'.canvas-node',
      bw: cs.borderTopWidth, bc: cs.borderTopColor, bg: cs.backgroundColor,
      bgClip: cs.backgroundClip, shadow: cs.boxShadow.slice(0,60)});
  }
  return out;
}"""

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950}, device_scale_factor=3)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}")
        time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.0)

        for nid, how in (("i1", "dblclick-title"), ("t1", "click")):
            pg.mouse.click(60, 800)      # 点空白
            time.sleep(0.5)
            if how == "click":
                # 真实鼠标单击会命中节点里的按钮（try-item）导致进编辑态，
                # 这里直接派发完整 pointer 序列 → React Flow 正常选中 → composer 出现
                pg.evaluate("""(id)=>{
                  const el=document.querySelector('.react-flow__node[data-id="'+id+'"]');
                  const b=el.getBoundingClientRect();
                  const x=b.x+b.width/2, y=b.y+b.height/2;
                  const opt={bubbles:true, cancelable:true, clientX:x, clientY:y, pointerId:1,
                             pointerType:'mouse', button:0, buttons:1, isPrimary:true};
                  el.dispatchEvent(new PointerEvent('pointerdown', opt));
                  window.dispatchEvent(new PointerEvent('pointerup', {...opt, buttons:0}));
                  el.dispatchEvent(new MouseEvent('click', {...opt, buttons:0}));
                }""", nid)
            else:
                # 图片节点有内容 → 双击标题栏把对话框叫出来
                t = pg.evaluate("""(id)=>{const el=document.querySelector('.react-flow__node[data-id="'+id+'"] .node-title');
                  if(!el) return null; const b=el.getBoundingClientRect();
                  return [b.x+b.width/2, b.y+b.height/2];}""", nid)
                pg.mouse.dblclick(t[0], t[1]) if t else None
            time.sleep(2.0)

            info = pg.evaluate(DUMP)
            print(f"\n===== {nid} ({how}) 有描边/阴影的元素 =====")
            for e in info:
                print(f"  [{e['path']:4}] {e['cls']:52} bw={e['bw']:6} bc={e['bc']:24} "
                      f"bg={e['bg']:22} clip={e.get('bgClip','-'):11} shadow={e.get('shadow','-')[:38]}")

            comp = pg.evaluate("""()=>{const e=document.querySelector('.node-composer');
              if(!e) return null; const b=e.getBoundingClientRect();
              return [b.x,b.y,b.width,b.height];}""")
            if not comp:
                print("  （对话框没出来）")
                continue
            path = f"{OUT}_{nid}.png"
            pg.screenshot(path=path)
            img = Image.open(path).convert("RGB")
            S = 3
            cx, cy, cw, ch = comp
            xM, yT = int((cx+cw/2)*S), int(cy*S)
            xL, yM = int(cx*S), int((cy+ch/2)*S)
            def px(x, y): return img.getpixel((min(max(x,0),img.width-1), min(max(y,0),img.height-1)))
            print(f"  对话框上边缘(外→内): " + " ".join(str(px(xM, yT+d)) for d in range(-3,4)))
            print(f"  对话框左边缘(外→内): " + " ".join(str(px(xL+d, yM)) for d in range(-3,4)))
            x0, y0 = max(0, xL-12), max(0, yT-12)
            cr = img.crop((x0, y0, xL+100, yT+100))
            cr = cr.resize((cr.width*8, cr.height*8), Image.NEAREST)
            cr.save(f"{OUT}_{nid}_8x.png")
            print(f"  8x: {OUT}_{nid}_8x.png")

        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("\n临时画布已删除")
