# -*- coding: utf-8 -*-
"""验证右键「创建副本」在选中节点**正下方**建一份一样的节点
   （用户 2026-10-18：「在下方创建的节点是我在当前选择的节点，在下方创建一样的节点」）。
同时确认菜单里**不再有**「在下方创建节点」那一项。"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
fails = []


def chk(n, ok, d=""):
    print(f"  {n} →", "✓" if ok else f"✗ {d}")
    if not ok:
        fails.append(n)


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_dup", "ratio": "16:9"}).json()
    cid = cv["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": [{"id": "t1", "type": "text", "position": {"x": -200, "y": -200},
                   "data": {"title": "源节点", "content": "DUP-CONTENT-888",
                            "meta": {"touched": True}, "width": 280, "height": 180}}],
        "edges": [], "viewport": {"x": 700, "y": 430, "zoom": 0.85}, "baseRevision": 0})
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1500, "height": 900})
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
            pg.goto(f"{BASE}/index.html?v={int(time.time())}")
            pg.wait_for_timeout(600)
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".react-flow", timeout=30000)
            pg.wait_for_timeout(4000)

            pos = pg.evaluate("""()=>{const n=document.querySelector('.react-flow__node[data-id="t1"]');
              const r=n.getBoundingClientRect();
              return [Math.round(r.x+r.width/2), Math.round(r.y+r.height/2)];}""")
            pg.mouse.click(pos[0], pos[1], button="right")
            pg.wait_for_timeout(1000)

            labels = [x.strip() for x in pg.locator("button").all_inner_texts()]
            heads = [x.split("\n")[0].strip() for x in labels]
            chk("① 菜单有「创建副本」", "创建副本" in heads)
            chk("① 菜单**没有**「在下方创建节点」",
                "在下方创建节点" not in heads, str([h for h in heads if "下方" in h]))

            dup = pg.locator("button").filter(has_text="创建副本").first
            if not dup.count():
                b.close()
                return 1
            dup.click()
            pg.wait_for_timeout(1600)

            n = pg.locator(".react-flow__node").count()
            chk("② 多出一个节点", n == 2, f"{n}")

            geo = pg.evaluate("""()=>{
              const src=document.querySelector('.react-flow__node[data-id="t1"] .canvas-node');
              if(!src) return null;
              const sb=src.getBoundingClientRect();
              const els=[...document.querySelectorAll('.react-flow__node')];
              const o=els.find(e=>e.dataset.id!=='t1');
              if(!o) return null;
              const cn=o.querySelector('.canvas-node')||o;
              const ob=cn.getBoundingClientRect();
              return {gap:Math.round(ob.top-sb.bottom), dx:Math.round(ob.left-sb.left),
                      txt:cn.innerText.replace(/\\n+/g,'|').slice(0,40)};}""")
            print("     源底边→副本顶边间隙:", geo and geo["gap"], "px | 水平偏移:", geo and geo["dx"], "px")
            print("     副本内容:", geo and geo["txt"])
            chk("② 副本在源节点**正下方**（间隙 10~60）",
                bool(geo) and 10 <= geo["gap"] <= 60, str(geo))
            # ±10px：节点边框 / 选中描边会带来几个 px 的视觉差（实测 -7px）
            chk("② 副本与源节点**左对齐**", bool(geo) and abs(geo["dx"]) <= 10, str(geo))
            chk("② 副本内容与源节点一致", bool(geo) and "DUP-CONTENT-888" in geo["txt"], str(geo))

            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_dup_below.png")
            if errs:
                print("  页面错误:", errs[:2])
                fails.append("页面报错")
            b.close()
    finally:
        c.delete(f"{BASE}/api/canvases/{cid}")
    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
