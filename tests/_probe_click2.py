# -*- coding: utf-8 -*-
"""定位「点击线后流动消失」的根因。

在真实画布上点击线，然后分别检查：
  · 锁定态（BaseEdge 上的 drop-shadow 滤镜）→ 判断 toggleEdgeLocked 有没有生效
  · React Flow 是否选中了这条边（.react-flow__edge.selected）→ 选中会重建 edges 数组
  · FlowEdge 是否被重挂载（DOM 节点 identity 变化）
  · flowPlay 状态（.cv-comet 数量）

关键假设：**点击边 → React Flow 选中它 → edges 数组重建 → FlowEdge 重挂载
→ useEffect cleanup 把 edgeLocked/flowAuto 全清掉 → 流动消失**。
"""
import time, httpx, sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)
CANVAS = sys.argv[1] if len(sys.argv) > 1 else "ecb208ce9754"

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CANVAS}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(5.0)

        # 找屏幕内的边
        info = pg.evaluate("""()=>{
            const out=[];
            document.querySelectorAll('.react-flow__edge').forEach((e,i)=>{
                const p=e.querySelector('path[stroke="transparent"]'); if(!p) return;
                const r=p.getBoundingClientRect();
                const cx=r.left+r.width/2, cy=r.top+r.height/2;
                if(cx>60&&cx<innerWidth-60&&cy>100&&cy<innerHeight-140)
                    out.push({i,cx:Math.round(cx),cy:Math.round(cy),d:e.getAttribute('data-id')});
            });
            return out;}""")
        if not info:
            print("没有屏幕内的边"); sys.exit(0)
        tgt = info[0]
        print(f"边 #{tgt['i']} ({tgt['cx']},{tgt['cy']}) id={tgt['d']}")

        # 给每条边打一个身份标记，用来检测重挂载
        pg.evaluate("""()=>{document.querySelectorAll('.react-flow__edge').forEach((e,i)=>{
            e.setAttribute('data-probe-id', String(i));});}""")

        def snap(tag):
            s = pg.evaluate("""()=>{
                const comet = document.querySelectorAll('.cv-comet').length;
                const dash  = document.querySelectorAll('.cv-dash').length;
                // 锁定标志：BaseEdge 上的 drop-shadow 白光
                let locked = 0;
                document.querySelectorAll('.react-flow__edge-path').forEach(p=>{
                    const f = getComputedStyle(p).filter || '';
                    if (f.includes('drop-shadow')) locked++;
                });
                // React Flow 选中的边
                const sel = document.querySelectorAll('.react-flow__edge.selected').length;
                return {comet, dash, locked, sel};
            }""")
            print(f"  [{tag}] cv-comet={s['comet']} dash={s['dash']} "
                  f"锁定边={s['locked']} ReactFlow选中={s['sel']}")
            return s

        pg.mouse.move(60, 900); time.sleep(0.8); snap("① 远处")
        pg.mouse.move(tgt['cx'], tgt['cy']); time.sleep(0.9); snap("② 线上")

        # 点击前记录 DOM 身份
        before = pg.evaluate("""()=>{
            const e=document.querySelector('.react-flow__edge');
            e.__probeMark = e; return true;}""")

        pg.mouse.click(tgt['cx'], tgt['cy']); time.sleep(0.9); snap("③ 点击后")

        # 检查重挂载：DOM 元素是否还是同一个对象
        remount = pg.evaluate("""()=>{
            const e=document.querySelector('.react-flow__edge');
            return e && e.__probeMark ? 'same' : 'REMOUNTED';
        }""")
        print(f"  → 边 DOM 是否重挂载: {remount}")

        pg.mouse.move(tgt['cx'] + 300, tgt['cy'] + 260); time.sleep(1.0)
        snap("④ 移开")

        b.close()
finally:
    pass
