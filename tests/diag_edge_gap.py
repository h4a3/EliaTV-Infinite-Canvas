# -*- coding: utf-8 -*-
"""量连线端点与节点边缘的实际间距。
对比四个基准：.react-flow__node 盒 / .canvas-node 卡片 / Handle 中心 / path 末端。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_gap", "ratio": "16:9"}).json()
cid = cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [
        {"id": "a", "type": "text", "position": {"x": -300, "y": -100},
         "data": {"title": "A", "content": "内容A", "meta": {"touched": True},
                  "width": 300, "height": 210}},
        {"id": "b", "type": "text", "position": {"x": 300, "y": 100},
         "data": {"title": "B", "content": "内容B", "meta": {"touched": True},
                  "width": 300, "height": 210}},
    ],
    "edges": [{"id": "e1", "source": "a", "target": "b",
               "sourceHandle": None, "targetHandle": None}],
    "viewport": {"x": 560, "y": 430, "zoom": 0.9}, "baseRevision": 0}).raise_for_status()

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.5)

        r = pg.evaluate("""()=>{
          const edge=document.querySelector('.react-flow__edge');
          const paths=[...edge.querySelectorAll('path')];
          // 取描边 2px 的那条可见线
          const line=paths.find(p=>{const w=getComputedStyle(p).strokeWidth;
            return parseFloat(w)>1 && parseFloat(w)<3;});
          const L=line.getTotalLength();
          const m=line.getScreenCTM();
          const end=line.getPointAtLength(L);
          const endX=m.a*end.x+m.c*end.y+m.e;

          const target=document.querySelector('.react-flow__node[data-id="b"]');
          const nodeBox=target.getBoundingClientRect();
          const card=target.querySelector('.canvas-node').getBoundingClientRect();
          const handle=target.querySelector('.react-flow__handle-left');
          const hb=handle? handle.getBoundingClientRect():null;

          return {
            lineEndX: Math.round(endX),
            nodeBoxLeft: Math.round(nodeBox.left),
            cardLeft: Math.round(card.left),
            handleCx: hb? Math.round(hb.x+hb.width/2):null,
            nodeW: Math.round(nodeBox.width),
            cardW: Math.round(card.width),
          };}""")
        print("量到的数据:", r)
        gap_vs_node = r["lineEndX"] - r["nodeBoxLeft"]
        gap_vs_card = r["lineEndX"] - r["cardLeft"]
        print(f"  线末端 - .react-flow__node 左边缘 = {gap_vs_node:+d}px")
        print(f"  线末端 - .canvas-node 卡片左边缘 = {gap_vs_card:+d}px")
        print("  →", "✓ 已贴合" if abs(gap_vs_card) <= 2 else
              f"✗ 差 {gap_vs_card}px（用户说的「差一点」）")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
    print("已清理")
