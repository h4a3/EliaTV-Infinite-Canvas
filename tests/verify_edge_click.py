# -*- coding: utf-8 -*-
"""连线点击交互回归（合成画布，布局可控 → 能精确命中线）。

覆盖用户描述的现象：
  ① 鼠标靠近线 → 有流动
  ② 点击线     → 锁定建立的是**这条线**
  ③ 移开       → 锁定保持、流动常驻
  ④ 点空白     → 解除锁定、无流光
  ⑤ 再点一次线 → 解除锁定

⚠️ 关键：找点必须用「elementFromPoint 命中的是**这条边**的可交互层」，
   否则会选到被节点盖住的位置（点到的是节点，不是线）。
"""
import time, sys, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_clickfx", "ratio": "16:9"}).json()
cid = cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [
        {"id": "a", "type": "text", "position": {"x": -430, "y": -100},
         "data": {"title": "A", "content": "A", "meta": {"touched": True},
                  "width": 260, "height": 150}},
        {"id": "b", "type": "text", "position": {"x": 260, "y": 160},
         "data": {"title": "B", "content": "B", "meta": {"touched": True},
                  "width": 260, "height": 150}},
    ],
    "edges": [{"id": "e_click", "source": "a", "target": "b",
               "sourceHandle": None, "targetHandle": None}],
    "viewport": {"x": 700, "y": 420, "zoom": 0.9}, "baseRevision": 0}).raise_for_status()

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 900})
        # ⚠️⚠️ 必须**一次导航**带上 ?v= 和 hash：
        #    两次 goto（先 /index.html?v= 再 /#/c/xxx）是**不同路径** → 触发整页重载
        #    → 丢掉 ?v= 缓存清除参数 → 浏览器用缓存里的旧 JS（探针读不到就是这个原因）。
        pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.0)

        def state():
            return pg.evaluate("""()=>{
                const flowing=[], locked=[];
                document.querySelectorAll('.react-flow__edge').forEach(e=>{
                    const id=e.getAttribute('data-id');
                    if(e.querySelector('.cv-comet')) flowing.push(id);
                    const base=e.querySelector('.react-flow__edge-path');
                    if(base && (getComputedStyle(base).filter||'').includes('drop-shadow')) locked.push(id);
                });
                return {flowing, locked,
                        comet: document.querySelectorAll('.cv-comet').length,
                        set: 'n/a', log: 'n/a'};
            }""")

        # 找真正能点到的线上的点
        pt = pg.evaluate("""()=>{
            for(const e of document.querySelectorAll('.react-flow__edge')){
                const p=e.querySelector('path[stroke="transparent"]');
                if(!p) continue;
                const L=p.getTotalLength(); const m=p.getScreenCTM();
                if(!L||!m) continue;
                for(let k=0;k<600;k++){
                    const q=p.getPointAtLength(L*k/600);
                    const x=m.a*q.x+m.c*q.y+m.e, y=m.b*q.x+m.d*q.y+m.f;
                    if(x<70||x>innerWidth-70||y<100||y>innerHeight-70) continue;
                    const el=document.elementFromPoint(x,y);
                    if(!el) continue;
                    const he=el.closest('.react-flow__edge');
                    if(he && he.getAttribute('data-id')===e.getAttribute('data-id'))
                        return {x:Math.round(x),y:Math.round(y),id:e.getAttribute('data-id')};
                }
            }
            return null;}""")
        if not pt:
            print("找不到可点的点"); b.close(); sys.exit(1)
        print(f"目标线 {pt['id']} 点({pt['x']},{pt['y']})\n")


        # ⚠️ 诊断：直接在 window 上装一个 pointerdown capture，看事件有没有到 window
        pg.evaluate("""()=>{
            window.__winHits = 0;
            window.addEventListener('pointerdown', () => { window.__winHits++; }, true);
        }""")

        # ① 远离
        pg.mouse.move(60, 850); time.sleep(1.0)
        s = state()
        check("① 远离 → 无流光", pt['id'] not in s['flowing'], f"comet={s['comet']}")

        # ② 靠近
        pg.mouse.move(pt['x'], pt['y']); time.sleep(1.1)
        s = state()
        check("② 靠近 → 有流动", pt['id'] in s['flowing'], f"comet={s['comet']}")

        # ③ 点击（用 down/up 代替 click —— click 内部可能带 move）
        pg.mouse.down(); time.sleep(0.15); pg.mouse.up(); time.sleep(0.9)
        s = state()
        print(f"      [探针计数] {pg.evaluate('()=>window.__probeCount')}  "
              f"[探针明细] {pg.evaluate('()=>window.__probe')}")
        print(f"      [window 收到 pointerdown 次数] {pg.evaluate('()=>window.__winHits')}")
        check("③ 点击 → 锁定这条线", pt['id'] in s['locked'], f"locked={s['locked']}")
        check("③ 点击 → 仍在流动", pt['id'] in s['flowing'])

        # ④ 移开
        pg.mouse.move(pt['x'] + 320, pt['y'] + 240); time.sleep(1.1)
        s = state()
        check("④ 移开 → 锁定保持、流动常驻",
              pt['id'] in s['locked'] and pt['id'] in s['flowing'],
              f"locked={s['locked']} flowing={s['flowing']}")
        pg.screenshot(path="tests/_clickfx_4_locked.png")

        # ⑤ 再点一次线 → 解除锁定
        pg.mouse.move(pt['x'], pt['y']); time.sleep(0.5)
        pg.mouse.click(pt['x'], pt['y']); time.sleep(0.8)
        pg.mouse.move(pt['x'] + 320, pt['y'] + 240); time.sleep(1.0)
        s = state()
        check("⑤ 再点一次 → 解除锁定", pt['id'] not in s['locked'], f"locked={s['locked']}")

        # ⑥ 点空白 → 无流光
        pg.mouse.click(60, 850); time.sleep(1.0)
        s = state()
        check("⑥ 点空白 → 无流光", pt['id'] not in s['flowing'], f"comet={s['comet']}")

        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
