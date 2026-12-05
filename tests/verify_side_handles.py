# -*- coding: utf-8 -*-
"""回归：节点**两侧**皆可牵线，且线从**实际起拖的那一侧**出来。

覆盖：
  ① 右端口 → 目标左端口：线从右边缘出，建边 (a,b)
  ② 左端口 → 目标右端口：线从**左边缘**出，建边 (b,a)（loose 模式方向自动翻转）
  ③ 左端口 → 目标左端口：线从左边缘出，建边 (b,a)
  ④ 右端口 → 目标右端口：线从右边缘出，建边 (a,b)
  ⑤ 反向（右→左）建边 (b,a)
  ⑥ 两侧端口都存在
  ⑦ 拖到空白处 → 出现「＋」按钮（两侧都试）

⚠️ 三个踩过的坑（写这个脚本时踩的）：
  · 拖拽中途**不要截图**（pg.screenshot 会打断指针捕获 → 误报「没建边」）。
  · 取「待定线起点」要用 `svg.pointer-events-none.absolute.inset-0` 里的 path，
    它的 d 是**容器坐标**；React Flow 原生 `.react-flow__connection-path` 的 d 是**流坐标**
    （且本项目把它 CSS 隐藏了，用户看不到它）。
  · `getScreenCTM()` **不含** CSS transform，屏幕坐标要自己乘 viewport 变换。
"""
import time, sys, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)

NODES = [
    {"id": "a", "type": "text", "position": {"x": -520, "y": -160},
     "data": {"title": "A", "content": "A", "meta": {"touched": True},
              "width": 300, "height": 210}},
    {"id": "b", "type": "text", "position": {"x": 320, "y": 120},
     "data": {"title": "B", "content": "B", "meta": {"touched": True},
              "width": 300, "height": 210}},
]

ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


def new_canvas(name):
    cv = c.post(BASE + "/api/canvases", json={"name": name, "ratio": "16:9"}).json()
    cid = cv["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": NODES, "edges": [],
        "viewport": {"x": 700, "y": 470, "zoom": 0.8}, "baseRevision": 0}).raise_for_status()
    return cid


def read_edges(cid):
    g = c.get(f"{BASE}/api/canvases/{cid}/graph").json()
    return [(e["source"], e["target"]) for e in g.get("edges", [])]


def hbox(pg, nid, side):
    return pg.evaluate("""([n,s])=>{const h=document.querySelector(`.react-flow__node[data-id="${n}"] .react-flow__handle-${s}`);
        if(!h) return null; const r=h.getBoundingClientRect();
        return [Math.round(r.left+r.width/2), Math.round(r.top+r.height/2)];}""", [nid, side])


def card_edges(pg, nid):
    return pg.evaluate("""(n)=>{const el=document.querySelector(`.react-flow__node[data-id="${n}"]`);
        const c=el.querySelector('.canvas-node')||el; const r=c.getBoundingClientRect();
        return {l:Math.round(r.left), r:Math.round(r.right)};}""", nid)


def pending_start(pg):
    """我们自绘的待定线起点（屏幕坐标）"""
    return pg.evaluate("""()=>{
        const s = document.querySelector('svg.pointer-events-none.absolute.inset-0');
        if (!s) return null;
        const p = s.querySelector('path'); if (!p) return null;
        const d = p.getAttribute('d')||''; const m = d.match(/M\\s*([-\\d.]+)[,\\s]+([-\\d.]+)/);
        if (!m) return null;
        const r = s.getBoundingClientRect();
        return [Math.round(r.left+parseFloat(m[1])), Math.round(r.top+parseFloat(m[2]))];
    }""")


def drag(pg, a, b, steps=20):
    pg.mouse.move(a[0], a[1]); pg.mouse.down()
    for i in range(1, steps + 1):
        pg.mouse.move(a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps)
        time.sleep(0.012)
    time.sleep(0.3)


def run_case(pg, name, from_side, to_side, expect_dir):
    """拉线一次，返回 (待定线起点屏幕坐标, 卡片左右边缘, 建出的边)"""
    print(f"\n{name}")
    cid = new_canvas(f"_tmp_{name}")
    try:
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(3.2)
        a, z = hbox(pg, "a", from_side), hbox(pg, "b", to_side)
        box = card_edges(pg, "a")
        print(f"   a.{from_side}={a} → b.{to_side}={z} | A 卡片 left={box['l']} right={box['r']}")
        drag(pg, a, z)
        st = pending_start(pg)
        if st:
            dl, dr = abs(st[0] - box['l']), abs(st[0] - box['r'])
            check("待定线从**起拖那一侧**出来", dl < dr if from_side == "left" else dr < dl,
                  f"起点x={st[0]} 距左{dl} / 距右{dr}")
        else:
            check("取到待定线起点", False)
        pg.mouse.up(); time.sleep(1.5)
        e = read_edges(cid)
        check(f"建边方向 = {expect_dir}", e == [expect_dir], f"实际={e}")
        return e
    finally:
        c.delete(f"{BASE}/api/canvases/{cid}")


try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)

        print("=" * 54)
        print("两侧拉线：起点方向 + 建边方向")
        print("=" * 54)
        run_case(pg, "R2L", "right", "left", ("a", "b"))
        run_case(pg, "L2R", "left", "right", ("b", "a"))
        run_case(pg, "L2L", "left", "left", ("b", "a"))
        run_case(pg, "R2R", "right", "right", ("a", "b"))

        # ⑤ 反向
        print("\n反向 R2L（b→a）")
        cid = new_canvas("_tmp_rev")
        try:
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(3.2)
            drag(pg, hbox(pg, "b", "right"), hbox(pg, "a", "left"))
            pg.mouse.up(); time.sleep(1.5)
            e = read_edges(cid)
            check("建边 (b,a)", e == [("b", "a")], f"实际={e}")
        finally:
            c.delete(f"{BASE}/api/canvases/{cid}")

        # ⑥ 两侧端口都存在
        print("\n两侧端口都存在")
        cid = new_canvas("_tmp_ports")
        try:
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(3.2)
            for nid in ("a", "b"):
                for side in ("left", "right"):
                    check(f"节点 {nid} 的 {side} 端口存在", hbox(pg, nid, side) is not None)
        finally:
            c.delete(f"{BASE}/api/canvases/{cid}")

        # ⑦ 拖到空白 → 出现「＋」按钮（两侧都试）
        print("\n拖到空白处出现「＋」")
        for side in ("left", "right"):
            cid = new_canvas(f"_tmp_plus_{side}")
            try:
                pg.goto(f"{BASE}/#/c/{cid}")
                pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(3.2)
                a = hbox(pg, "a", side)
                drag(pg, a, [a[0] - 260, a[1] + 200])
                pg.mouse.up(); time.sleep(1.2)
                has = pg.evaluate("()=>!!document.querySelector('.connect-plus')")
                check(f"从 {side} 端口拖到空白 → 出现「＋」", has)
                pg.keyboard.press("Escape"); time.sleep(0.3)
            finally:
                c.delete(f"{BASE}/api/canvases/{cid}")

        pg.screenshot(path="tests/_side_handles_final.png")

finally:
    pass

print("\n" + "=" * 54)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
