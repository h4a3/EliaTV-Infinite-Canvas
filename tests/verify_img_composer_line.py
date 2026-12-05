# -*- coding: utf-8 -*-
"""在**图片节点**上复验对话框内部描边（对应用户截图那种：
+参考/标记/风格 + 参考图行 + 提示词框 + Seedream 胶囊行）。
图片节点有内容时 composer 只在双击标题栏出现，这里直接派发 dblclick 事件。"""
import time, json, sqlite3, httpx
from playwright.sync_api import sync_playwright
from PIL import Image

BASE = "http://127.0.0.1:8100"
OUT = "E:/EliaTV-Infinite-Canvas/tests/_hairimg"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]
TX = con.execute("select id, canvas_id from nodes where type='text' limit 1").fetchone()

c = http("POST", "/api/canvases", {"name": "_tmp_imgline", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": 0, "y": -230},
         "data": {"title": "文本", "content": "一段提示词", "meta": {"touched": True},
                  "width": 300, "height": 200}},
        {"id": "i1", "type": "image", "position": {"x": 0, "y": 0},
         "data": {"title": "图片", "content": "", "meta": {}, "fileId": FID,
                  "width": 320, "height": 180}},
    ],
    "edges": [], "viewport": {"x": 420, "y": 340, "zoom": 1}, "baseRevision": 0})

DUMP = """()=>{
  const out=[]; const comp=document.querySelector('.node-composer');
  if(!comp) return {err:'no composer'};
  const cs=getComputedStyle(comp);
  out.push({cls:'.node-composer', bw:cs.borderTopWidth, bc:cs.borderTopColor,
            bg:cs.backgroundColor, shadow:cs.boxShadow.slice(0,44)});
  comp.querySelectorAll('*').forEach(e=>{
    const s=getComputedStyle(e); const w=parseFloat(s.borderTopWidth)||0;
    if(w>0 && s.borderTopStyle!=='none'
       && !/rgba\\(0, 0, 0, 0\\)|transparent/.test(s.borderTopColor))
      out.push({cls:(e.className.toString()||e.tagName).slice(0,50),
                bw:s.borderTopWidth, bc:s.borderTopColor, bg:s.backgroundColor});
  });
  const b=comp.getBoundingClientRect();
  return {out, rect:[b.x,b.y,b.width,b.height]};
}"""

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950}, device_scale_factor=3)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.0)

        # 双击图片节点标题栏 → 叫出对话框
        t = pg.evaluate("""()=>{const el=document.querySelector('.react-flow__node[data-id="i1"] .node-title');
          if(!el) return null; const b=el.getBoundingClientRect();
          return [b.x+b.width/2, b.y+b.height/2];}""")
        print("标题栏坐标:", t)
        if t:
            # 真实鼠标双击在有 transform 的节点上经常凑不出 dblclick 阈值，
            # 直接派发 dblclick 事件（onDoubleClick 是 React 的合成事件，走 bubbling 就能命中）
            pg.evaluate("""()=>{
              const el=document.querySelector('.react-flow__node[data-id="i1"] .node-title');
              if(!el) return;
              const b=el.getBoundingClientRect();
              const x=b.x+b.width/2, y=b.y+b.height/2;
              const o={bubbles:true, cancelable:true, clientX:x, clientY:y,
                       pointerId:1, pointerType:'mouse', button:0, buttons:0, isPrimary:true, detail:2};
              el.dispatchEvent(new PointerEvent('pointerdown', {...o, buttons:1}));
              el.dispatchEvent(new PointerEvent('pointerup', o));
              el.dispatchEvent(new MouseEvent('dblclick', o));
            }""")
        time.sleep(2.2)

        r = pg.evaluate(DUMP)
        if r.get("err"):
            print("对话框没出来:", r)
        else:
            print("\n===== 图片节点对话框：有描边的元素 =====")
            for e in r["out"]:
                print(f"  {e['cls']:50} bw={e['bw']:6} bc={e['bc']:24} bg={e['bg']}")
            cx, cy, cw, ch = r["rect"]
            pg.screenshot(path=f"{OUT}_full.png")
            img = Image.open(f"{OUT}_full.png").convert("RGB")
            S = 3
            xM, yT = int((cx+cw/2)*S), int(cy*S)
            xL = int(cx*S); yF = int((cy+ch-4)*S)   # 底栏上边线位置附近
            def px(x, y): return img.getpixel((min(max(x,0),img.width-1), min(max(y,0),img.height-1)))
            print("\n对话框左边缘(外→内):", [px(xL+d, int((cy+ch/2)*S)) for d in range(-3,4)])
            # 提示词框上边线：找 textarea 位置
            ta = pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              if(!t) return null; const b=t.getBoundingClientRect();
              return [b.x,b.y,b.width,b.height];}""")
            if ta:
                tx, ty, tw, th = ta
                ytop = int(ty*S)
                print("提示词框上边缘(外→内):", [px(int((tx+tw/2)*S), ytop+d) for d in range(-3,4)])
                x0, y0 = max(0, int(tx*S)-12), max(0, ytop-12)
                cr = img.crop((x0, y0, int(tx*S)+90, ytop+90))
                cr = cr.resize((cr.width*8, cr.height*8), Image.NEAREST)
                cr.save(f"{OUT}_ta_8x.png")
                print("8x:", f"{OUT}_ta_8x.png")
            else:
                print("（没找到 textarea）")
            # 整块对话框截图
            x0, y0 = max(0, int(cx*S)-8), max(0, int(cy*S)-8)
            cr = img.crop((x0, y0, int((cx+cw)*S)+8, int((cy+ch)*S)+8))
            cr.save(f"{OUT}_composer.png")
            print("对话框截图:", f"{OUT}_composer.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
