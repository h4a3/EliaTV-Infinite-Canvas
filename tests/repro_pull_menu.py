# -*- coding: utf-8 -*-
"""按用户真实操作顺序复现：
  文本节点 --拉线到空白处--> 弹菜单 --点「图片节点」--> 新图片节点自动连线
然后双击新图片节点标题，看对话框参考行里有没有文本胶囊。
"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_pull", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": 0, "y": 0},
         "data": {"title": "文本", "content": "赛博朋克风格的雨夜街道",
                  "meta": {"touched": True}, "width": 300, "height": 200}},
    ],
    "edges": [], "viewport": {"x": 500, "y": 420, "zoom": 0.85}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".react-flow__handle", state="attached", timeout=30000)
        time.sleep(4.5)

        # 1) 从文本节点 source 锚点拉线到空白
        src = pg.evaluate("""()=>{const h=document.querySelector(
            '.react-flow__node[data-id="t1"] .react-flow__handle-right');
          const b=h.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")
        print("文本节点 source:", src)
        pg.mouse.move(src[0], src[1]); time.sleep(0.3)
        pg.mouse.down(); time.sleep(0.2)
        pg.mouse.move(src[0]+260, src[1]+180, steps=14); time.sleep(0.4)
        pg.mouse.up()
        time.sleep(1.8)

        menu = pg.evaluate("""()=>{
          const el=[...document.querySelectorAll('div,section')]
            .find(e=>/添加节点/.test(e.textContent||'') && e.getBoundingClientRect().width>200
                   && e.getBoundingClientRect().width<600);
          return el? {w:Math.round(el.getBoundingClientRect().width)} : null;}""")
        print("菜单:", menu)

        # 2) 点菜单里的「图片节点」
        clicked = pg.evaluate("""()=>{
          const btn=[...document.querySelectorAll('button')].find(b=>
            /^图片节点/.test((b.textContent||'').trim()));
          if(!btn) return [...document.querySelectorAll('button')]
              .map(b=>(b.textContent||'').trim().slice(0,12)).filter(t=>t).slice(0,40);
          btn.click(); return true;}""")
        print("点图片节点:", clicked)
        if clicked is not True:
            print("按钮列表:", clicked)
        time.sleep(2.5)

        g = http("GET", f"/api/canvases/{CID}/graph")
        print("\n库里节点:", [(n['id'], n['type']) for n in g['nodes']])
        print("库里边:", [(e['source'], e['target']) for e in g['edges']])

        newimg = [n['id'] for n in g['nodes'] if n['type']=='image']
        if not newimg:
            print("没建出图片节点"); b.close(); raise SystemExit
        nid = newimg[0]

        # 3) 双击新图片节点标题 → 对话框
        pg.evaluate("""(id)=>{
          const el=document.querySelector('.react-flow__node[data-id="'+id+'"] .node-title');
          if(!el) return;
          const b=el.getBoundingClientRect(); const x=b.x+b.width/2,y=b.y+b.height/2;
          const o={bubbles:true,cancelable:true,clientX:x,clientY:y,pointerId:1,
                   pointerType:'mouse',button:0,buttons:0,isPrimary:true,detail:2};
          el.dispatchEvent(new PointerEvent('pointerdown',{...o,buttons:1}));
          el.dispatchEvent(new PointerEvent('pointerup',o));
          el.dispatchEvent(new MouseEvent('dblclick',o));
        }""", nid)
        time.sleep(2.2)
        r = pg.evaluate("""()=>{
          const comp=document.querySelector('.node-composer');
          if(!comp) return {err:'no composer'};
          return {refRow: !!comp.querySelector('.ref-row'),
                  textChips: comp.querySelectorAll('.ref-chip-text').length,
                  imgChips: comp.querySelectorAll('.ref-chip:not(.ref-chip-text)').length,
                  hint: comp.querySelector('.ref-hint')?.textContent || null};}""")
        print("\n新图片节点对话框参考行:", r)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_pull.png")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
