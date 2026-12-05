# -*- coding: utf-8 -*-
"""验证输入框右键 = 编辑菜单（用户 2026-10-18 给了 LibTV 截图）。

用**视频节点**测：空视频节点选中即显示 composer（输入框一定可见）。
⚠️ 别用 text/audio 节点 —— 它们的 textarea 是隐藏的（探针实测 28×4.7px、不可见），
   点不到，测出来是假失败。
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
    cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_ecm", "ratio": "16:9"}).json()
    cid = cv["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": [{"id": "v1", "type": "video", "position": {"x": -200, "y": -160},
                   "data": {"title": "", "content": "", "meta": {"touched": True},
                            "width": 320, "height": 320}}],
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

            pos = pg.evaluate("""()=>{const n=document.querySelector('.react-flow__node[data-id="v1"]');
              const r=n.getBoundingClientRect();
              return [Math.round(r.x+r.width/2), Math.round(r.y+22)];}""")
            pg.mouse.click(pos[0], pos[1])
            pg.wait_for_timeout(1500)

            ta = pg.locator(".node-composer textarea").first
            chk("① 空视频节点有输入框", ta.count() > 0 and ta.is_visible())
            if not (ta.count() and ta.is_visible()):
                print("     textarea 数:", pg.locator("textarea").count())
                return 1
            tb = ta.bounding_box()
            ta.click()
            pg.keyboard.type("hello 编辑菜单")
            pg.wait_for_timeout(500)

            pg.mouse.click(tb["x"] + tb["width"] / 2, tb["y"] + tb["height"] / 2,
                           button="right")
            pg.wait_for_timeout(1000)
            # ⚠️ 按钮文字是两行（标题 + 快捷键）→ 要按首行匹配，
            #    直接用整串去 in 会因为带换行而匹配不上（假失败）
            labels = [x.strip() for x in pg.locator("button").all_inner_texts()]
            heads = [x.split("\n")[0].strip() for x in labels]
            want = ["复制", "剪切", "粘贴", "全选"]
            got = [w for w in want if w in heads]
            chk("② 编辑菜单四项齐全", got == want, f"实际 {got}")
            kbd = pg.evaluate("""()=>[...document.querySelectorAll('button')]
                .map(b=>b.innerText.replace(/\\n/g,' ')).filter(t=>/Ctrl\\+[A-Z]/.test(t))""")
            print("     快捷键提示:", kbd)
            chk("② 有 Ctrl 快捷键提示", len(kbd) >= 3, str(kbd))

            # 「导出」是底部 Dock 的常驻按钮，不是右键菜单 → 从断言里排除
            canvas_items = [i for i in heads if i in ("上传", "添加节点", "撤销", "粘贴节点")]
            chk("③ 不同时弹画布菜单", not canvas_items, str(canvas_items))
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_edit_menu.png")

            # 选中文字后「复制」应可点
            pg.keyboard.press("Control+A")
            pg.wait_for_timeout(300)
            pg.mouse.click(tb["x"] + tb["width"] / 2, tb["y"] + tb["height"] / 2,
                           button="right")
            pg.wait_for_timeout(800)
            cd = pg.evaluate("""()=>{const x=[...document.querySelectorAll('button')]
                .find(e=>e.innerText.trim().startsWith('复制')); return x?x.disabled:null;}""")
            chk("④ 选中文字后「复制」可点", cd is False, str(cd))

            # 「全选」能用
            pg.locator("button").filter(has_text="全选").first.click()
            pg.wait_for_timeout(500)
            sel_len = pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              return t?t.selectionEnd-t.selectionStart:0;}""")
            chk("⑤ 全选能选中全部文字", sel_len > 0, f"选中 {sel_len} 字")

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
