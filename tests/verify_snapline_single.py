# -*- coding: utf-8 -*-
"""验证：① 对齐参考线同一时刻只显示一条（X/Y 同时命中时不出现十字）
     ② 松手后两个方向都精确对齐（显示只画一条，落位两个方向都要生效）
做法：把被拖节点同时对齐到 ref2 的右边缘和 ref1 的下边缘。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

c = http("POST", "/api/canvases", {"name": "_tmp_snap2", "ratio": "16:9"})
CID = c["id"]
http("PUT", f"/api/canvases/{CID}/graph", {
    "nodes": [
        {"id": "ref1", "type": "text", "position": {"x": 0, "y": 0},
         "data": {"title": "参考1", "content": "参考节点1", "meta": {"touched": True},
                  "width": 300, "height": 200}},
        {"id": "ref2", "type": "text", "position": {"x": 400, "y": 0},
         "data": {"title": "参考2", "content": "参考节点2", "meta": {"touched": True},
                  "width": 300, "height": 200}},
        {"id": "drag", "type": "text", "position": {"x": 412, "y": 268},
         "data": {"title": "被拖", "content": "被拖动节点", "meta": {"touched": True},
                  "width": 300, "height": 200}},
    ],
    "edges": [], "viewport": {"x": 380, "y": 260, "zoom": 1}, "baseRevision": 0})

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.0)

        rect = pg.evaluate("""()=>{
          const g=(id)=>{const e=document.querySelector('.react-flow__node[data-id="'+id+'"] .canvas-node');
            const b=e.getBoundingClientRect();
            return {x:b.x,y:b.y,w:b.width,h:b.height};};
          return {ref1:g('ref1'), ref2:g('ref2'), drag:g('drag'), zoom:1};}""")
        print("拖动前 rect:", {k: (round(v['x'],1), round(v['y'],1)) if isinstance(v, dict) else v
                                for k, v in rect.items()})

        # ⚠️ DOM 高度(210) ≠ 库里 height(200)：文本节点标题行/边框占位会让实测高一点。
        # 对齐目标是 React Flow 的 position + data.height（那才是真正的模型），
        # 所以目标位移必须按 flow 坐标算，再乘 zoom 转成屏幕位移，否则基准会差十几像素。
        gg = http("GET", f"/api/canvases/{CID}/graph")
        pos = {n["id"]: (n["position"]["x"], n["position"]["y"],
                         n["data"].get("width"), n["data"].get("height"))
               for n in gg["nodes"]}
        z = 1.0
        # drag 的右边缘 → ref2 的右边缘；drag 的上边缘 → ref1 的下边缘
        want_dx = (pos["ref2"][0] + pos["ref2"][2]) - (pos["drag"][0] + pos["drag"][2])
        want_dy = (pos["ref1"][1] + pos["ref1"][3]) - pos["drag"][1]
        # 当前实际（从 DOM 反推 flow）
        cur_dx = (rect['drag']['x'] - rect['ref2']['x']) / z
        cur_dy = (rect['drag']['y'] - rect['ref1']['y']) / z
        target_dx = (want_dx - cur_dx) * z
        target_dy = (want_dy - cur_dy) * z
        cx = rect['drag']['x'] + rect['drag']['w'] / 2
        cy = rect['drag']['y'] + rect['drag']['h'] / 2
        print(f"需要位移(屏幕): dx={target_dx:.1f} dy={target_dy:.1f}")

        pg.mouse.move(cx, cy); time.sleep(0.3)
        pg.mouse.down(); time.sleep(0.3)
        # 分步靠近，最后停在目标位置
        for i in range(1, 7):
            pg.mouse.move(cx + target_dx * i / 6, cy + target_dy * i / 6, steps=4)
            time.sleep(0.35)

        lines = pg.evaluate("""()=>({
          v: document.querySelectorAll('.snapline-v').length,
          h: document.querySelectorAll('.snapline-h').length,
          total: document.querySelectorAll('.snapline').length})""")
        print("拖动中参考线:", lines,
              "→ ✓ 只有一条" if lines["total"] == 1 else f"✗ {lines['total']} 条")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_snap_drag.png")

        pg.mouse.up()
        time.sleep(2.0)

        g = http("GET", f"/api/canvases/{CID}/graph")
        pos = {n["id"]: (n["position"]["x"], n["position"]["y"],
                         n["data"].get("width"), n["data"].get("height"))
               for n in g["nodes"]}
        print("\n落库坐标:")
        for k, v in pos.items():
            print(f"  {k}: x={v[0]} y={v[1]} w={v[2]} h={v[3]}")
        d, r1, r2 = pos["drag"], pos["ref1"], pos["ref2"]
        gap_r = abs((d[0] + d[2]) - (r2[0] + r2[2]))       # 与 ref2 的右边缘
        gap_b = abs(d[1] - (r1[1] + r1[3]))                # 与 ref1 的下边缘
        print(f"\n  与 ref2 右边缘差: {gap_r:.2f}px  →", "✓ 对齐" if gap_r < 1 else "✗ 没对齐")
        print(f"  与 ref1 下边缘差: {gap_b:.2f}px  →", "✓ 对齐" if gap_b < 1 else "✗ 没对齐")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
