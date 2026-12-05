# -*- coding: utf-8 -*-
"""验证输入框的鼠标选择（用户 2026-10-18 实测报障）：
  ① 右键菜单点「全选」→ 之前会**自动返回画布**（焦点丢了）
  ② 左键长按选文字 → 之前会变成**拖动节点**
"""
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
    cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_sel", "ratio": "16:9"}).json()
    cid = cv["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": [{"id": "t1", "type": "video", "position": {"x": -220, "y": -180},
                   "data": {"title": "", "content": "",
                            "meta": {"touched": True}, "width": 340, "height": 340}}],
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

            # 选中节点 → composer 出现
            pos = pg.evaluate("""()=>{const n=document.querySelector('.react-flow__node[data-id="t1"]');
              const r=n.getBoundingClientRect();
              return [Math.round(r.x+r.width/2), Math.round(r.y+r.height/2)];}""")
            pg.mouse.click(pos[0], pos[1])
            pg.wait_for_timeout(1500)
            ta = pg.locator(".node-composer textarea").first
            chk("① 节点里有输入框", ta.count() > 0 and ta.is_visible())
            if not (ta.count() and ta.is_visible()):
                b.close()
                return 1
            ta.click()
            pg.keyboard.type("这一段文字需要能长按选中它 ABCDEFG")
            pg.wait_for_timeout(600)

            cls = pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              return t? t.className:'';}""")
            print("     textarea class:", cls[:70])
            # ⚠️ React Flow 查的是**祖先链**里的 .nodrag，
            #    textarea 自身没有、但父容器 .node-composer 有，效果一样
            has_cls = "nodrag" in cls
            has_anc = pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              let n=t; while(n){ if((n.className||'').includes('nodrag')) return true; n=n.parentElement; }
              return false;}""")
            chk("② textarea 或其祖先带 nodrag（不拖动节点）", has_cls or has_anc,
                f"自身={has_cls} 祖先={has_anc}")

            # ① 长按拖选文字
            tb = ta.bounding_box()
            node_before = pg.evaluate("""()=>{const n=document.querySelector('.react-flow__node[data-id="t1"]');
              return {x:Math.round(n.getBoundingClientRect().x),
                      y:Math.round(n.getBoundingClientRect().y)};}""")
            # 从文字中间往右拖
            pg.mouse.move(tb["x"] + 40, tb["y"] + 20)
            pg.mouse.down()
            pg.wait_for_timeout(180)
            for k in range(1, 7):
                pg.mouse.move(tb["x"] + 40 + k * 22, tb["y"] + 20)
                pg.wait_for_timeout(60)
            pg.mouse.up()
            pg.wait_for_timeout(500)
            sel = pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              return t? t.selectionEnd - t.selectionStart : -1;}""")
            node_after = pg.evaluate("""()=>{const n=document.querySelector('.react-flow__node[data-id="t1"]');
              return {x:Math.round(n.getBoundingClientRect().x),
                      y:Math.round(n.getBoundingClientRect().y)};}""")
            print("     选中字符数:", sel, "| 节点位置:", node_before, "→", node_after)
            chk("③ 长按拖选能选中文字", sel > 0, f"选中 {sel}")
            moved = abs(node_after["x"] - node_before["x"]) + abs(node_after["y"] - node_before["y"])
            chk("③ 长按拖选**不会拖动节点**", moved <= 2, f"位移 {moved}px")

            # ④ 右键菜单「全选」
            pg.mouse.click(tb["x"] + 40, tb["y"] + 20, button="right")
            pg.wait_for_timeout(900)
            allsel = pg.locator("button").filter(has_text="全选").first
            chk("④ 右键菜单有「全选」", allsel.count() > 0)
            if allsel.count():
                allsel.click()
                pg.wait_for_timeout(700)
                sel2 = pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
                  return t? t.selectionEnd - t.selectionStart : -1;}""")
                focus_ok = pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
                  return t=== document.activeElement || t.contains(document.activeElement);}""")
                print("     全选后选中字符:", sel2, "| 焦点仍在输入框:", focus_ok)
                chk("④ 全选生效", sel2 > 0, f"选中 {sel2}")
                chk("④ 全选后焦点**没有跑掉**（不返回画布）", focus_ok)

            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_select_text.png")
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
