# -*- coding: utf-8 -*-
"""在用户真实画布上排查连线渲染：
逐条边计算「源节点锚点 → 目标节点锚点」的屏幕坐标，看 SVG 里画的 path
是否与理论位置一致（判断是"没画"还是"画歪了"）。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"

c = httpx.Client(trust_env=False, timeout=30)
g = c.get(f"{BASE}/api/canvases/{CANVAS}/graph").json()
nodes = {n["id"]: n for n in g["nodes"]}
print(f"库里: 节点 {len(g['nodes'])}  边 {len(g['edges'])}")

dangling = 0
for e in g["edges"]:
    s_ok = e["source"] in nodes
    t_ok = e["target"] in nodes
    if not (s_ok and t_ok):
        dangling += 1
        print(f"  ⚠ 悬空边: {e['source']} → {e['target']}  src存在={s_ok} tgt存在={t_ok}")
print(f"悬空边: {dangling}")

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.5)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)

    r = pg.evaluate("""()=>{
      const nodes={};
      document.querySelectorAll('.react-flow__node[data-id]').forEach(n=>{
        const c=n.querySelector('.canvas-node');
        const b=(c||n).getBoundingClientRect();
        nodes[n.getAttribute('data-id')]={l:b.left,t:b.top,w:b.width,h:b.height,
                                          right:b.right,bottom:b.bottom};
      });
      const paths=[...document.querySelectorAll('.react-flow__edge-path')];
      const info=paths.map((p,i)=>{
        const L=p.getTotalLength();
        const mid=p.getPointAtLength(L/2);
        const m=p.getScreenCTM();
        return {i, len:Math.round(L),
                mx:Math.round(m.a*mid.x+m.c*mid.y+m.e),
                my:Math.round(m.b*mid.x+m.d*mid.y+m.f),
                d:(p.getAttribute('d')||'').slice(0,52)};
      });
      return {nodeCount:Object.keys(nodes).length, pathCount:paths.length,
              paths:info, nodes};
    }""")
    print(f"\nDOM: 节点 {r['nodeCount']}  path {r['pathCount']}")
    print("\n每条 path 的中点屏幕坐标:")
    for p in r["paths"][:6]:
        print(f"  #{p['i']} len={p['len']:>5} 中点=({p['mx']},{p['my']})  {p['d']}")
    print("\n各节点在视口内的位置:")
    for k, v in list(r["nodes"].items())[:6]:
        print(f"  {k[:14]:16} x={v['l']:.0f}..{v['right']:.0f}  y={v['t']:.0f}..{v['bottom']:.0f}")
    b.close()
