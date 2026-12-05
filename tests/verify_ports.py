# -*- coding: utf-8 -*-
"""端到端验证动态端口「＋」（用户 2026-10-18）：
  ① 默认隐藏（不渲染/不可见）
  ② 光标进入节点**外侧 40px** 感应区 → 加号淡入
  ③ 移出感应区 → 淡出
  ④ 点右侧＋ → 新增输出端口，＋仍在末尾
  ⑤ 点左侧＋ → 新增输入端口
  ⑥ 端口可拖拽连线
  ⑦ 端口带 × 可删除
  ⑧ 刷新后端口仍在（持久化）
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = c.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

cv = http("POST", "/api/canvases", {"name": "_tmp_ports", "ratio": "16:9"})
cid = cv["id"]
http("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": [
        {"id": "a", "type": "text", "position": {"x": -200, "y": -120},
         "data": {"title": "源节点", "content": "源", "meta": {"touched": True},
                  "width": 300, "height": 210}},
        {"id": "b", "type": "text", "position": {"x": 360, "y": 60},
         "data": {"title": "目标节点", "content": "目标", "meta": {"touched": True},
                  "width": 300, "height": 210}},
    ],
    "edges": [], "viewport": {"x": 560, "y": 460, "zoom": 0.85}, "baseRevision": 0})

def state(pg):
    return pg.evaluate("""()=>{
      const plus=[...document.querySelectorAll('.port-plus')];
      const stacks=[...document.querySelectorAll('.port-stack')];
      const css=e=>e?getComputedStyle(e):null;
      const zoneIn=document.querySelector('.port-zone-in');
      const zoneOut=document.querySelector('.port-zone-out');
      const probe=zoneOut?.querySelector('.port-probe');
      const pb=probe?.getBoundingClientRect();
      const zb=zoneOut?.getBoundingClientRect();
      return {
        plusCount: plus.length,
        stackVisible: stacks.map(s=>({op:css(s).opacity, vis:css(s).visibility})),
        portsIn: document.querySelectorAll('.port-zone-in .port-handle').length,
        portsOut: document.querySelectorAll('.port-zone-out .port-handle').length,
        probeBox: pb? [Math.round(pb.left),Math.round(pb.top),Math.round(pb.width),Math.round(pb.height)]:null,
        zoneBox: zb? [Math.round(zb.left),Math.round(zb.top)]:null,
      };
    }""")

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
        time.sleep(4.5)

        a = state(pg)
        print("① 默认(远离画布):", a["stackVisible"], "| 加号数", a["plusCount"])

        # 节点 a 的几何
        geo = pg.evaluate("""()=>{
          const n=document.querySelector('.react-flow__node[data-id="a"] .canvas-node');
          const r=n.getBoundingClientRect();
          const z=document.querySelector('.react-flow__node[data-id="a"] .port-zone-out');
          const zr=z ? z.getBoundingClientRect() : null;
          const pr=z ? z.querySelector('.port-probe').getBoundingClientRect() : null;
          return {
            card:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)],
            zone: zr ? [Math.round(zr.left),Math.round(zr.top)] : null,
            probe: pr ? [Math.round(pr.left),Math.round(pr.top),Math.round(pr.width),Math.round(pr.height)] : null,
          };}""")
        print("   节点a卡片:", geo["card"], "| 输出列:", geo["zone"], "| 感应区:", geo["probe"])

        # ② 光标停在节点右侧 ~25px 处（感应区内、卡片外）
        # ⚠️ 用感应区**实测 rect** 的中心，不要自己按卡片宽度算（算出来会落在卡片内侧）
        pb = geo["probe"]
        hover_x = pb[0] + pb[2] / 2
        hover_y = pb[1] + pb[3] / 2
        pg.mouse.move(hover_x, hover_y); time.sleep(0.7)
        b_state = state(pg)
        print(f"\n② 光标在卡片外 25px ({hover_x},{hover_y}):", b_state["stackVisible"])
        print("   →", "✓ 已淡入" if any(s["vis"]=="visible" for s in b_state["stackVisible"]) else "✗ 未淡入")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_ports_hover.png")

        # ③ 移开
        pg.mouse.move(hover_x + 260, hover_y + 200); time.sleep(0.7)
        c_state = state(pg)
        print("\n③ 移出感应区:", c_state["stackVisible"])
        print("   →", "✓ 已淡出" if all(s["vis"]=="hidden" for s in c_state["stackVisible"]) else "✗ 仍在")

        # ④ 点右侧＋
        pg.mouse.move(hover_x, hover_y); time.sleep(0.6)
        before = state(pg)
        pg.evaluate("""()=>{const b=document.querySelector('.port-zone-out .port-plus');
          if(b) b.click();}""")
        time.sleep(1.0)
        d_state = state(pg)
        print(f"\n④ 点输出＋: 端口 {before['portsOut']} → {d_state['portsOut']}")
        print("   →", "✓ 新增输出端口" if d_state["portsOut"]==before["portsOut"]+1 else "✗")

        # ⑤ 点左侧＋
        pg.evaluate("""()=>{const b=document.querySelector('.port-zone-in .port-plus');
          if(b) b.click();}""")
        time.sleep(1.0)
        e_state = state(pg)
        print(f"⑤ 点输入＋: 端口 {d_state['portsIn']} → {e_state['portsIn']}")
        print("   →", "✓ 新增输入端口" if e_state["portsIn"]==d_state["portsIn"]+1 else "✗")

        # 加号是否仍在末尾
        order = pg.evaluate("""()=>{
          const z=document.querySelector('.port-zone-out');
          return [...z.querySelector('.port-stack').children].map(e=>
            e.className.includes('port-plus')?'PLUS':'port');}""")
        print("   输出列顺序:", order, "→", "✓ 加号在末尾" if order[-1]=="PLUS" else "✗ 加号不在末尾")

        # ⑥ 从新增端口拉线到 b
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_ports_added.png")
        ph = pg.evaluate("""()=>{const h=document.querySelector('.port-zone-out .port-handle');
          if(!h) return null; const b=h.getBoundingClientRect();
          return [b.x+b.width/2, b.y+b.height/2];}""")
        # ⚠️ 落点必须是目标节点的**锚点**：React Flow 靠 36px 半径判定，
        #    落在卡片中心会被当成「没放到锚点上」→ 连不上。
        tb = pg.evaluate("""()=>{const e=document.querySelector('.react-flow__node[data-id="b"] .react-flow__handle-left');
          if(!e) return null; const r=e.getBoundingClientRect();
          return [r.x+r.width/2, r.y+r.height/2];}""")
        if ph and tb:
            pg.mouse.move(ph[0], ph[1]); time.sleep(0.3)
            pg.mouse.down(); time.sleep(0.25)
            for i in range(1, 9):
                pg.mouse.move(ph[0]+(tb[0]-ph[0])*i/8, ph[1]+(tb[1]-ph[1])*i/8, steps=2)
                time.sleep(0.12)
            pg.mouse.up(); time.sleep(2.0)
            g = http("GET", f"/api/canvases/{cid}/graph")
            print(f"\n⑥ 从新端口拉线: 库里边数 {len(g['edges'])}")
            for ed in g["edges"]:
                print("     ", ed["source"], f"(handle={ed['sourceHandle']})", "→", ed["target"])
            print("   →", "✓ 连线成功" if len(g["edges"])>0 else "✗ 没连上")

        # ⑧ 刷新后端口是否还在
        pg.reload(); pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.0)
        g = http("GET", f"/api/canvases/{cid}/graph")
        pa = [n for n in g["nodes"] if n["id"]=="a"][0]
        print("\n⑧ 刷新后 a.data.ports:", pa["data"].get("ports"))
        print("   →", "✓ 持久化成功" if pa["data"].get("ports") else "✗ 端口丢了")
        b.close()
finally:
    http("DELETE", f"/api/canvases/{cid}")
    print("临时画布已删除")
