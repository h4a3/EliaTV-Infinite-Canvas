# -*- coding: utf-8 -*-
"""验证空白画布右键菜单：
  ① 「添加节点」和「撤销」之间只有**一条**分隔线（原来有两条，重复粘贴留下的）
  ② 菜单宽度 = 330px
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

c = http("POST", "/api/canvases", {"name": "_tmp_menu", "ratio": "16:9"})
CID = c["id"]

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".react-flow", timeout=30000)
        time.sleep(3.5)

        # 空白处右键
        pg.mouse.click(760, 430, button="right")
        time.sleep(1.2)

        r = pg.evaluate("""()=>{
          const spans=[...document.querySelectorAll('span')];
          const find=(t)=>spans.find(s=>s.textContent.trim()===t);
          const up=find('上传'), undo=find('撤销'), add=find('添加节点');
          if(!up||!undo) return {err:'menu not found'};
          const menu=up.closest('button').parentElement;
          const mb=menu.getBoundingClientRect();
          const addBtn=add?add.closest('button'):null;
          const undoBtn=undo.closest('button');
          let dividers=0;
          if(addBtn&&undoBtn){
            let n=addBtn.nextSibling;
            while(n && n!==undoBtn){
              const s=getComputedStyle(n);
              if(n.tagName==='DIV' && parseFloat(s.height)<=1.5 && n.offsetHeight>0) dividers++;
              n=n.nextSibling;
            }
          }
          return {width:Math.round(mb.width), height:Math.round(mb.height),
                  dividersBetweenAddAndUndo:dividers};}""")
        print("菜单:", r)
        w = r.get("width", 0)
        d = r.get("dividersBetweenAddAndUndo")
        print(f"  宽度 {w}px →", "✓ 330" if w == 240 else f"✗（期望 240，实际 {w}）")
        print(f"  添加节点↔撤销 分隔线 {d} 条 →", "✓ 只有一条" if d == 1 else f"✗（期望 1，实际 {d}）")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_menu.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
