# -*- coding: utf-8 -*-
"""量拖拽期流光线的端点偏差：
  · 线起点 vs 节点右锚点（容器坐标）
  · 线末端 vs 鼠标当前位置（容器坐标）
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_dragpos", "ratio": "16:9"}).json()
cid = cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [{"id": "a", "type": "text", "position": {"x": -300, "y": -120},
               "data": {"title": "A", "content": "A", "meta": {"touched": True},
                        "width": 300, "height": 210}}],
    "edges": [], "viewport": {"x": 560, "y": 430, "zoom": 0.9}, "baseRevision": 0}).raise_for_status()

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.0)

        hA = pg.evaluate("""()=>{const h=document.querySelector(
            '.react-flow__node[data-id="a"] .react-flow__handle-right');
          const b=h.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")

        # 拖到一个明确的目标点
        TARGET = (820, 600)
        pg.mouse.move(hA[0], hA[1]); time.sleep(0.4)
        pg.mouse.down(); time.sleep(0.35)
        for i in range(1, 8):
            pg.mouse.move(hA[0] + (TARGET[0]-hA[0])*i/7,
                          hA[1] + (TARGET[1]-hA[1])*i/7, steps=2)
            time.sleep(0.12)
        time.sleep(0.6)

        r = pg.evaluate("""(target)=>{
          const svg=[...document.querySelectorAll('svg')]
            .find(s=>(s.getAttribute('class')||'').includes('overflow-visible'));
          if(!svg) return {err:'no svg'};
          const paths=[...svg.querySelectorAll('path')].filter(p=>p.getAttribute('d'));
          if(!paths.length) return {err:'no paths'};
          // 取最短的那条做基准（拖尾/主体 dash 不同，d 相同）
          const p0=paths[0];
          const L=p0.getTotalLength();
          const m=p0.getScreenCTM();
          const s=p0.getPointAtLength(0), e=p0.getPointAtLength(L);
          const sx=m.a*s.x+m.c*s.y+m.e, sy=m.b*s.x+m.d*s.y+m.f;
          const ex=m.a*e.x+m.c*e.y+m.e, ey=m.b*e.x+m.d*e.y+m.f;
          // 锚点屏幕位置
          const h=document.querySelector(
            '.react-flow__node[data-id="a"] .react-flow__handle-right').getBoundingClientRect();
          return {
            lineStart:[Math.round(sx),Math.round(sy)],
            lineEnd:[Math.round(ex),Math.round(ey)],
            handleCenter:[Math.round(h.x+h.width/2),Math.round(h.y+h.height/2)],
            mouse:target,
            startGap:[Math.round(sx-(h.x+h.width/2)), Math.round(sy-(h.y+h.height/2))],
            endGap:[Math.round(ex-target[0]), Math.round(ey-target[1])],
          };}""", TARGET)
        print("量到的数据:")
        for k, v in r.items():
            print(f"  {k}: {v}")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
    print("已清理")
