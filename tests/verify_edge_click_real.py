# -*- coding: utf-8 -*-
"""在**用户真实画布**上验证连线点击交互（修复后）。

覆盖用户描述的现象：
  ① 鼠标靠近线 → 有流动
  ② 点击线     → 锁定建立（**这条线**被锁，不是旁边那条）
  ③ 移开       → 锁定保持，流动常驻
  ④ 点空白     → 解除锁定，无流光

⚠️ 找点方式：用「elementFromPoint 命中的是 .react-flow__edge 内部的 path」来定位
   —— 这才是用户真正能点到线的位置（被节点盖住的地方点不到线）。
"""
import time, httpx, sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)
CANVAS = sys.argv[1] if len(sys.argv) > 1 else "ecb208ce9754"

ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


def flow_state(pg):
    """返回 {comet总数, 正在流的边id集合, 被锁定的边id集合}"""
    return pg.evaluate("""()=>{
        const flowing=[], locked=[];
        document.querySelectorAll('.react-flow__edge').forEach(e=>{
            const id=e.getAttribute('data-id');
            if(e.querySelector('.cv-comet')) flowing.push(id);
            const base=e.querySelector('.react-flow__edge-path');
            if(base && (getComputedStyle(base).filter||'').includes('drop-shadow')) locked.push(id);
        });
        return {comet:document.querySelectorAll('.cv-comet').length, flowing, locked};
    }""")


try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CANVAS}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.5)
        pg.evaluate("()=>{document.querySelector('.react-flow__controls-fitview')?.click();}")
        time.sleep(2.5)

        # 找真正能点到的线（elementFromPoint 命中 edge 内的 path）
        pt = pg.evaluate("""()=>{
            const cands=[];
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
                    // ⚠️ 必须真的命中「这条边的可交互层」才算数：
                    //    命中节点(DIV/IMG)说明那个位置被节点盖住了，点不到线。
                    const hitEdge = el.closest('.react-flow__edge');
                    if(hitEdge && hitEdge.getAttribute('data-id')===e.getAttribute('data-id')){
                        cands.push({x:Math.round(x),y:Math.round(y),id:e.getAttribute('data-id')});
                        break;
                    }
                }
            }
            return cands.length?cands[0]:null;}""")
        if not pt:
            print("找不到可点的线"); b.close(); sys.exit(1)
        print(f"目标线 {pt['id']}  点({pt['x']},{pt['y']})\n")

        # ① 远离
        pg.mouse.move(25, 935); time.sleep(1.0)
        s1 = flow_state(pg)
        check("① 远离 → 该线无流光", pt['id'] not in s1['flowing'],
              f"在流的边={[f[8:18] for f in s1['flowing']]}")

        # ② 靠近
        pg.mouse.move(pt['x'], pt['y']); time.sleep(1.1)
        s2 = flow_state(pg)
        check("② 靠近 → 该线有流动", pt['id'] in s2['flowing'],
              f"comet={s2['comet']}")

        # ③ 点击
        pg.mouse.click(pt['x'], pt['y']); time.sleep(0.9)
        s3 = flow_state(pg)
        check("③ 点击 → 锁定的是**这条线**", pt['id'] in s3['locked'],
              f"locked={[l[8:18] for l in s3['locked']]}")
        check("③ 点击 → 仍有流动", pt['id'] in s3['flowing'])

        # ④ 移开
        pg.mouse.move(pt['x'] + 340, pt['y'] + 270); time.sleep(1.1)
        s4 = flow_state(pg)
        check("④ 移开 → 锁定保持、流动常驻", pt['id'] in s4['locked'] and pt['id'] in s4['flowing'],
              f"locked={[l[8:18] for l in s4['locked']]} flowing={[f[8:18] for f in s4['flowing']]}")
        pg.screenshot(path="tests/_fixed_4_locked.png")

        # ⑤ 点空白（挑一个确定没有线的地方）
        blank = pg.evaluate("""()=>{
            for(let y=880;y>120;y-=40) for(let x=40;x<innerWidth-40;x+=40){
                const el=document.elementFromPoint(x,y);
                if(el && el.closest('.react-flow__edge')) continue;
                if(el && el.closest('.react-flow__node')) continue;
                return [x,y];
            }
            return null;}""")
        if blank:
            pg.mouse.click(blank[0], blank[1]); time.sleep(1.1)
            s5 = flow_state(pg)
            check("⑤ 点空白 → 解除锁定、无流光",
                  pt['id'] not in s5['locked'] and pt['id'] not in s5['flowing'],
                  f"locked={[l[8:18] for l in s5['locked']]} flowing={[f[8:18] for f in s5['flowing']]}")

        b.close()
finally:
    pass

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
