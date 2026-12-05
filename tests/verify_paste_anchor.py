# -*- coding: utf-8 -*-
"""验证：右键复制节点 → 在空白处右键粘贴 → 落在**鼠标停留处**（用户 2026-10-18）。"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CID = "__paste_anchor__"
fails = []


def chk(n, ok, d=""):
    print(f"  {n} →", "✓" if ok else f"✗ {d}")
    if not ok:
        fails.append(n)


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    # 建一个干净的专属画布（别用 3a0888c3b030 —— 上面堆了别的测试节点）
    g = {"revision": 0}
    g["nodes"] = []
    g["nodes"] = [{"id": "src1", "type": "text", "position": {"x": -400, "y": -300},
                   "data": {"title": "源节点", "content": "SRC-CONTENT-777",
                            "meta": {"touched": True}, "width": 260, "height": 160}}]
    _cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_anchor", "ratio": "16:9"}).json()
    globals()["CID"] = _cv["id"]
    c.put(f"{BASE}/api/canvases/{CID}/graph",
          json={"nodes": g["nodes"], "edges": [],
                "viewport": {"x": 800, "y": 450, "zoom": 0.85},
                "baseRevision": 0})

    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}")
        pg.wait_for_timeout(500)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".react-flow", timeout=30000)
        pg.wait_for_timeout(4000)

        # 源节点位置（画布坐标）
        src = pg.evaluate("""()=>{const n=document.querySelector('[data-id="src1"]');
          const r=n.getBoundingClientRect();
          return {screen:[Math.round(r.x+r.width/2), Math.round(r.y+r.height/2)]};}""")
        print("     源节点屏幕坐标:", src["screen"])

        # ① 右键源节点 → 点「复制」
        pg.mouse.click(src["screen"][0], src["screen"][1], button="right")
        pg.wait_for_timeout(900)
        items = pg.evaluate("""()=>[...document.querySelectorAll('div,button,span')]
          .filter(e=>e.children.length===0 && e.textContent.trim().length<=6)
          .map(e=>e.textContent.trim()).filter(Boolean)""")
        print("     右键菜单项:", [i for i in items if i in
                                     ("复制", "副本", "创建副本", "粘贴", "删除")])
        copy = pg.locator("text=复制").first
        if copy.count():
            copy.click()
            pg.wait_for_timeout(1000)
            chk("① 右键复制成功", True)
        else:
            chk("① 右键菜单有「复制」", False, str(items[:12]))
            return 1

        # ② 在**空白处**右键（远离源节点）→ 粘贴
        target = [1050, 680]          # 屏幕坐标，刻意远离源节点
        pg.mouse.move(target[0], target[1])
        pg.wait_for_timeout(300)
        pg.mouse.click(target[0], target[1], button="right")
        pg.wait_for_timeout(900)
        pv = pg.locator("text=粘贴").first
        if not pv.count():
            chk("② 空白右键菜单有「粘贴」", False)
            return 1
        pv.click()
        pg.wait_for_timeout(1500)

        n = pg.locator(".react-flow__node").count()
        chk("② 粘贴后多一个节点", n == 2, f"{n}")

        # ③ 新节点内容 == 源节点内容
        same = pg.evaluate("""()=>[...document.querySelectorAll('.react-flow__node')]
          .filter(n=>n.innerText.includes('SRC-CONTENT-777')).length""")
        chk("③ 副本内容一致", same == 2, f"{same} 个含该内容")

        # ④ 新节点落在**右键处**（而不是源位置+40）
        geo = pg.evaluate("""()=>{
          const els=[...document.querySelectorAll('.react-flow__node')]
            .filter(n=>n.innerText.includes('SRC-CONTENT-777'));
          if(els.length<2) return null;
          const a=els[0].getBoundingClientRect(), b=els[1].getBoundingClientRect();
          return {dleft: Math.round(Math.abs(a.x-b.x)),
                  dtop: Math.round(Math.abs(a.y-b.y))};}""")
        # 右键点 (1050,680)，源节点在屏幕左上 → 距离应 > 200px
        chk("④ 副本落在右键处（不是源位置+40）",
            bool(geo) and max(geo["dleft"], geo["dtop"]) > 200, str(geo))
        print("     两节点屏幕距离:", geo)

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_paste_anchor.png")
        if errs:
            print("  页面错误:", errs[:2])
            fails.append("页面报错")
        b.close()
    c.delete(f"{BASE}/api/canvases/{CID}")
    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
