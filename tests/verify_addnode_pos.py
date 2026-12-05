# -*- coding: utf-8 -*-
"""验证右键「添加节点」创建的位置（用户 2026-10-18）。

右键菜单里选一种节点 → 节点应该出现在**右键处**，而不是视口中心/原点。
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
    cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_addpos", "ratio": "16:9"}).json()
    cid = cv["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": [], "edges": [],
        "viewport": {"x": 800, "y": 450, "zoom": 0.85}, "baseRevision": 0})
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

            # 右键位置（刻意偏离视口中心）
            RX, RY = 1050, 650
            pg.mouse.click(RX, RY, button="right")
            pg.wait_for_timeout(900)
            pg.locator("text=添加节点").first.click()
            pg.wait_for_timeout(900)
            item = pg.locator("button").filter(has_text="文本").first
            chk("① 添加节点子菜单有「文本」", item.count() > 0)
            if item.count():
                item.click()
                pg.wait_for_timeout(1600)

            n = pg.locator(".react-flow__node").count()
            chk("② 创建出一个节点", n == 1, f"{n}")

            # 节点中心是否落在右键处附近（节点创建时按左上角定位，+160/+90 偏移）
            geo = pg.evaluate("""()=>{const el=document.querySelector('.react-flow__node');
              if(!el) return null; const r=el.getBoundingClientRect();
              return {cx:Math.round(r.x+r.width/2), cy:Math.round(r.y+r.height/2),
                      x:Math.round(r.x), y:Math.round(r.y),
                      w:Math.round(r.width), h:Math.round(r.height)};}""")
            print("     右键点:", [RX, RY], "节点盒:", geo)
            # 节点的**左上角**应对准右键处（addNodeAt 内部按 top-left + 偏移定位）
            dx = abs(geo["x"] - RX)
            dy = abs(geo["y"] - RY)
            chk("③ 节点落在右键位置（±120px）", dx < 120 and dy < 120,
                f"偏移 {dx}×{dy}")

            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_addnode_pos.png")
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
