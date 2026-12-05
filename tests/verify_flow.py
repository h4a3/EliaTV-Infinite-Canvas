# -*- coding: utf-8 -*-
"""验证连线流光粒子：
  ① 新建连线 → 播一次动画
  ② 单次播放，播完停止（不再循环）
  ③ 已有静态连线默认不播放
  ④ 拖动节点 → 重播
  ⑤ 线条粗细与参考图一致（2px）
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_flow", "ratio": "16:9"}).json()
cid = cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [
        {"id": "a", "type": "text", "position": {"x": -280, "y": -80},
         "data": {"title": "A", "content": "内容A", "meta": {"touched": True},
                  "width": 300, "height": 210}},
        {"id": "b", "type": "text", "position": {"x": 340, "y": 120},
         "data": {"title": "B", "content": "内容B", "meta": {"touched": True},
                  "width": 300, "height": 210}},
    ],
    "edges": [], "viewport": {"x": 560, "y": 430, "zoom": 0.9}, "baseRevision": 0}).raise_for_status()


def particle_count(pg):
    """数带 dasharray 的彩色 path —— 播动画时是 3 条（辉光/拖尾/主体）。"""
    return pg.evaluate("""()=>{
      const paths=[...document.querySelectorAll('.react-flow__edge path, path')];
      return paths.filter(p=>{
        const da=p.getAttribute('stroke-dasharray');
        if(!da) return false;
        const st=getComputedStyle(p);
        return st.stroke && st.stroke!=='none' && st.stroke!=='transparent'
               && !st.stroke.includes('20, 20, 20');
      }).length;}""")


try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.0)

        print("③ 初始（无连线）粒子层:", particle_count(pg), "→",
              "✓ 无动画" if particle_count(pg) == 0 else "✗ 有残留")

        # 拖线建边
        card = pg.evaluate("""()=>{const b=document.querySelector(
            '.react-flow__node[data-id="a"] .canvas-node').getBoundingClientRect();
          return [Math.round(b.left),Math.round(b.top),Math.round(b.right),Math.round(b.bottom)];}""")
        # ⚠️ 必须用 **Handle 本体** 中心，不是视觉圆：圆有 translateX(-11px) 偏移，
        #    React Flow 按 Handle 位置判定连接起点，按圆拖会连不上（实测 0 条边）。
        pb = pg.evaluate("""()=>{const h=document.querySelector(
            '.react-flow__node[data-id="a"] .react-flow__handle-right');
          const b=h.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")
        tb = pg.evaluate("""()=>{const h=document.querySelector(
            '.react-flow__node[data-id="b"] .react-flow__handle-left');
          const b=h.getBoundingClientRect(); return [b.x+b.width/2, b.y+b.height/2];}""")

        pg.mouse.move(pb[0], pb[1]); time.sleep(0.5)
        pg.mouse.down(); time.sleep(0.3)
        for i in range(1, 9):
            pg.mouse.move(pb[0]+(tb[0]-pb[0])*i/8, pb[1]+(tb[1]-pb[1])*i/8, steps=2)
            time.sleep(0.12)
        pg.mouse.up()

        # ① 建边瞬间就应有粒子
        peak = 0
        for _ in range(14):
            peak = max(peak, particle_count(pg)); time.sleep(0.12)
        print("① 建边后粒子层峰值:", peak, "→", "✓ 有动画" if peak > 0 else "✗ 没播")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_flow_mid.png")

        # ② 播完停止
        time.sleep(2.5)
        after = particle_count(pg)
        print("② 2.5s 后粒子层:", after, "→", "✓ 已停止" if after == 0 else "✗ 仍在循环")
        again = particle_count(pg)
        time.sleep(1.2)
        print("   再等 1.2s:", particle_count(pg), "→",
              "✓ 确认不循环" if particle_count(pg) == 0 and again == 0 else "✗ 还在动")

        # ⑤ 线条粗细
        sw = pg.evaluate("""()=>{const ps=[...document.querySelectorAll('.react-flow__edge path')]
            .map(p=>getComputedStyle(p).strokeWidth).filter(v=>v!=='0.01px');
          return ps.length? ps[0] : null;}""")
        print("⑤ 连线粗细:", sw, "→", "✓ 接近 LibTV 的 2px" if sw and float(sw.replace('px','')) >= 1.8 else "?")

        # ④ 拖动节点 → 重播
        cx, cy = card[0] + 150, card[1] + 105
        pg.mouse.move(cx, cy); time.sleep(0.3)
        pg.mouse.down(); time.sleep(0.3)
        for i in range(1, 6):
            pg.mouse.move(cx + 22*i/5, cy - 8*i/5, steps=2); time.sleep(0.12)
        peak2 = 0
        for _ in range(8):
            peak2 = max(peak2, particle_count(pg)); time.sleep(0.1)
        pg.mouse.up()
        print("④ 拖动节点时粒子峰值:", peak2, "→", "✓ 重播了" if peak2 > 0 else "✗ 没重播")

        time.sleep(2.5)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_flow_final.png")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
    print("已清理")
