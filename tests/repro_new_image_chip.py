# -*- coding: utf-8 -*-
"""按用户描述的场景复现：
  已有 文本节点 --连线--> 旧图片节点（旧图正常显示文本胶囊）
  然后**新建一个图片节点**，连到同一个文本节点 → 看新节点是否丢胶囊
关键怀疑：新建节点 meta.refImages / 空 content 导致 connectedTexts 过滤掉。
"""
import time, sqlite3, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

con = sqlite3.connect("E:/EliaTV-Infinite-Canvas/data/workbench.db")
FID = con.execute("select file_id from nodes where type='image' and file_id is not null limit 1").fetchone()[0]

c = http("POST", "/api/canvases", {"name": "_tmp_new", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "t1", "type": "text", "position": {"x": 0, "y": 0},
         "data": {"title": "文本", "content": "赛博朋克风格的雨夜街道",
                  "meta": {"touched": True}, "width": 300, "height": 210}},
        # 旧图片节点：有 fileId，已连上文本节点
        {"id": "old", "type": "image", "position": {"x": 420, "y": 0},
         "data": {"title": "旧图", "content": "", "meta": {"refImages": [FID], "refImage": FID},
                  "fileId": FID, "width": 320, "height": 180}},
        # 新图片节点：**没有 fileId**（模拟刚新建的空图片节点），同样连上文本节点
        {"id": "new", "type": "image", "position": {"x": 420, "y": 300},
         "data": {"title": "新图", "content": "", "meta": {}, "width": 320, "height": 180}},
    ],
    "edges": [
        {"id": "e1", "source": "t1", "target": "old", "sourceHandle": None, "targetHandle": None},
        {"id": "e2", "source": "t1", "target": "new", "sourceHandle": None, "targetHandle": None},
    ],
    "viewport": {"x": 380, "y": 260, "zoom": 0.8}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)

        def clickNode(nid):
            """真实鼠标点击节点卡片空白处（避开里面的按钮）。"""
            r = pg.evaluate("""(id)=>{const e=document.querySelector('.react-flow__node[data-id="'+id+'"] .canvas-node');
              if(!e) return null; const b=e.getBoundingClientRect();
              // 取卡片右上角空白（标题行右侧、没按钮的位置）
              return [b.x + b.width - 12, b.y + 6];}""", nid)
            if r:
                pg.mouse.click(r[0], r[1])
                time.sleep(1.8)

        def openComposerByTitle(nid):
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
            time.sleep(2.0)

        def probe():
            return pg.evaluate("""()=>{
              const comp=document.querySelector('.node-composer');
              if(!comp) return {err:'no composer'};
              return {refRow: !!comp.querySelector('.ref-row'),
                      textChips: comp.querySelectorAll('.ref-chip-text').length,
                      imgChips: comp.querySelectorAll('.ref-chip:not(.ref-chip-text)').length,
                      hint: comp.querySelector('.ref-hint')?.textContent || null};}""")

        openComposerByTitle("old")
        r1 = probe()
        print("旧图片节点（有 fileId）:", r1)
        pg.mouse.click(40, 900); time.sleep(1.2)

        clickNode("new")
        r2 = probe()
        print("新图片节点（无 fileId）:", r2)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_newimg.png")

        # 顺便看看前端内存里 connectedTexts 的输入是否齐全
        print("\n两个节点的 data:", pg.evaluate("""()=>{
          const o={};
          ['t1','old','new'].forEach(id=>{
            const e=document.querySelector('.react-flow__node[data-id="'+id+'"]');
            o[id]=e? (e.innerText||'').replace(/\\s+/g,' ').slice(0,50):null;});
          return o;}"""))
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
