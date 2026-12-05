# -*- coding: utf-8 -*-
"""聚焦验证：垂直方向对齐（只把节点上边拖到 ref1 的下边附近）
判定只看库里的 flow 坐标，避免 DOM 高度(210)≠ 库高(200) 造成的基准误差。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

c = http("POST", "/api/canvases", {"name": "_tmp_snapy", "ratio": "16:9"})
CID = c["id"]
# drag 的上边 y=204，ref1 的下边 y=200 → 差 4px（阈值 12px 内），一点就吸
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "ref1", "type": "text", "position": {"x": 0, "y": 0},
         "data": {"title": "参考", "content": "参考节点", "meta": {"touched": True},
                  "width": 300, "height": 200}},
        {"id": "drag", "type": "text", "position": {"x": 420, "y": 204},
         "data": {"title": "被拖", "content": "被拖动节点", "meta": {"touched": True},
                  "width": 300, "height": 200}},
    ],
    "edges": [], "viewport": {"x": 400, "y": 300, "zoom": 1}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.0)

        r = pg.evaluate("""()=>{
          const e=document.querySelector('.react-flow__node[data-id="drag"] .canvas-node');
          const b=e.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")
        pg.mouse.move(r[0], r[1]); time.sleep(0.3)
        pg.mouse.down(); time.sleep(0.3)
        # 只在垂直方向小幅抖动 3px（保持 X 不命中，验证只出横线）
        for d in (2, -1, 3, 0):
            pg.mouse.move(r[0], r[1] + d, steps=3); time.sleep(0.4)

        lines = pg.evaluate("""()=>({
          v: document.querySelectorAll('.snapline-v').length,
          h: document.querySelectorAll('.snapline-h').length,
          total: document.querySelectorAll('.snapline').length})""")
        print("拖动中参考线:", lines,
              "→ ✓ 只有一条" if lines["total"] == 1 else f"✗ {lines['total']} 条")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_snapy_drag.png")

        pg.mouse.up()
        time.sleep(2.0)

        g = http("GET", f"/api/canvases/{CID}/graph")
        pos = {n["id"]: (n["position"]["x"], n["position"]["y"],
                         n["data"].get("width"), n["data"].get("height"))
               for n in g["nodes"]}
        d, r1 = pos["drag"], pos["ref1"]
        print(f"落库: drag y={d[1]}  ref1 data 下边={r1[1]+r1[3]}")
        # ⚠️ 判定要看 **DOM 边缘**（那才是眼睛看到的对齐），不能拿 data.height 比：
        # 文本节点渲染高度固定 TEXT_H=210，而 data.height 可能存着 200（历史值），
        # 两者差 10px，用 data 判会误报成「没对齐」。
        vis = pg.evaluate("""()=>{
          const g=(id)=>{const e=document.querySelector('.react-flow__node[data-id="'+id+'"] .canvas-node');
            const b=e.getBoundingClientRect(); return {t:b.top,b:b.bottom,l:b.left,r:b.right};};
          return {ref1:g('ref1'), drag:g('drag')};}""")
        gapv = abs(vis['drag']['t'] - vis['ref1']['b'])
        gapd = abs(vis['drag']['r'] - vis['ref2']['r']) if False else 0
        print(f"DOM: ref1 底边={vis['ref1']['b']:.1f}  drag 顶边={vis['drag']['t']:.1f}")
        print(f"视觉对齐差: {gapv:.2f}px →", "✓ 精确对齐" if gapv < 1 else "✗")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
