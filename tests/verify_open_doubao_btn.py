# -*- coding: utf-8 -*-
"""验证失败提示里的「打开豆包网页确认」按钮（用户 2026-10-18）。

场景：构造一条**已失败**、且错误里带豆包会话链接的任务
（截图里的「等待豆包『确认生成』超时（600 秒）…可手动打开 https://www.doubao.com/chat/xxx」），
看节点上是不是出现一个**按钮**（而不是裸链接），点了会不会调 open_confirm。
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
    cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_openbtn", "ratio": "16:9"}).json()
    cid = cv["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": [{"id": "v1", "type": "video", "position": {"x": -160, "y": -160},
                   "data": {"title": "", "content": "一只橘猫在窗台上打盹，阳光洒进来",
                            "meta": {"touched": True}, "width": 320, "height": 320}}],
        "edges": [], "viewport": {"x": 640, "y": 420, "zoom": 0.85}, "baseRevision": 0})
    # 造一条 failed 任务，error 用截图里的真实文案
    tid = "opnbtn01"
    c.post(f"{BASE}/api/generate/video", json={
        "prompt": "一只橘猫在窗台上打盹", "duration": 5, "ratio": "16:9",
        "model": "seedance_v2.0", "provider": "doubao", "mode": "image", "count": 1,
        "canvas_id": cid, "source_node_id": "v1",
        "client_op_id": tid,
    })
    time.sleep(2)
    # 直接改 DB：把它置为 failed + 带豆包链接的错误
    import sqlite3, os
    dbp = None
    for cand in ("data/workbench.db", "data/app.db", "data/workbench.sqlite3"):
        if os.path.exists(os.path.join(os.getcwd(), cand)):
            dbp = cand
            break
    print("     找到 db:", dbp)
    if dbp:
        con = sqlite3.connect(dbp)
        con.execute(
            "UPDATE tasks SET status='failed', provider_task_id='69689739', error=? "
            "WHERE client_op_id=?",
            ("等待豆包「确认生成」超时（600 秒）。自动确认已尝试。"
             "可手动打开 https://www.doubao.com/chat/38447799536962306 点击后重新提交", tid),
        )
        con.commit(); con.close()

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
            pg.wait_for_timeout(4500)

            btn = pg.locator("button").filter(has_text="打开豆包网页确认").first
            chk("① 失败提示里有按钮", btn.count() > 0)
            # 裸链接应该已被移除
            has_raw_link = pg.evaluate(
                "()=>[...document.querySelectorAll('a')].some(a=>/doubao\\.com\\/chat\\//.test(a.href))")
            chk("① 不再有裸 URL 链接", not has_raw_link, "还有 <a> 链接")
            if btn.count():
                pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_open_btn.png")
                # 点它（后端会用该账号 cookies 打开豆包窗口 —— 这里只看请求发出）
                calls = []
                pg.on("request", lambda r: calls.append(r.url)
                      if "open_confirm" in r.url else None)
                btn.click()
                pg.wait_for_timeout(3000)
                chk("② 点击后调了 open_confirm 接口",
                    any("open_confirm" in u for u in calls), str(calls))
                msg = pg.evaluate("""()=>{
                  const el=document.querySelector('.react-flow__node');
                  return el? el.innerText.replace(/\\n+/g,' | ').slice(0,120):'';}""")
                print("     节点文案:", msg)
                pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_open_btn_after.png")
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
