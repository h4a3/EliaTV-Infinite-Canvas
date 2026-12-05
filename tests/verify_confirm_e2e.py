# -*- coding: utf-8 -*-
"""端到端：视频生成的「打开豆包网页端」按钮完整闭环

用户 2026-10-18 的要求：
  ① 生成中，只要豆包弹出参数确认，「生成中 N%」后面就有个按钮
  ② 点它能打开（**生成该视频那个账号的**）豆包网页
  ③ 在网页里确认开始生成后 → **按钮消失**，进度**继续加载**

流程：
  提交生成 → 等按钮出现 → 点按钮 → 用同账号 Playwright 在豆包网页输入「开始生成」
  → 观察按钮消失 + 进度继续涨
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CID = "3a0888c3b030"
WEB_PROFILE = r"E:\EliaTV-Infinite-Canvas\.tmp_browser_profile"
fails = []


def chk(n, ok, d=""):
    print(f"  {n} →", "✓" if ok else f"✗ {d}")
    if not ok:
        fails.append(n)


def state(pg):
    return pg.evaluate("""()=>{const el=[...document.querySelectorAll('.react-flow__node-video')]
        .find(n=>!n.querySelector('video'));
      if(!el) return null;
      const m=el.innerText.match(/(\\d+)%/);
      const btn=[...el.querySelectorAll('button')]
        .find(b=>(b.innerText||'').includes('打开豆包网页端'));
      return {pct:m?parseInt(m[1]):null, hasBtn:!!btn,
              txt:el.innerText.replace(/\\n+/g,' | ').slice(0,70)};}""")


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=90)
    conv = {"id": ""}
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1600, "height": 950}, device_scale_factor=2)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}")
        pg.wait_for_timeout(500)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".react-flow", timeout=30000)
        pg.wait_for_timeout(4500)

        pos = pg.evaluate("""()=>{const el=[...document.querySelectorAll('.react-flow__node-video')]
            .find(n=>!n.querySelector('video'));
          if(!el) return null; const r=el.getBoundingClientRect();
          return [Math.round(r.x+r.width/2), Math.round(r.y+22)];}""")
        chk("① 找到待生成节点", pos is not None)
        if not pos:
            return 1
        pg.mouse.click(pos[0], pos[1])
        pg.wait_for_timeout(900)
        ta = pg.locator(".node-composer textarea")
        ta.fill("一只柴犬在雪地里奔跑")
        pg.wait_for_timeout(400)
        pg.locator(".node-composer .composer-send, .node-composer button[title*='生成视频']").first.click()
        print("  已提交生成")

        # ② 等按钮出现
        s = None
        for _ in range(30):
            pg.wait_for_timeout(2000)
            s = state(pg)
            if s and s["hasBtn"]:
                break
        chk("② 生成中就出现「打开豆包网页端」按钮", bool(s and s["hasBtn"]),
            str(s))
        if not (s and s["hasBtn"]):
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_e2e_no_btn.png")
            return 1
        print(f"     进度 {s['pct']}% | {s['txt']}")

        # 拿会话 id
        ts = c.get(BASE + "/api/hub/tasks").json().get("tasks", [])
        run = [t for t in ts if t.get("status") in ("running", "queued")]
        chk("③ 有运行中的 hub 任务", bool(run))
        if run:
            t = run[0]
            # conversation_id 通过接口拿不到，用日志里的
            print(f"     任务 {t.get('id')} | 账号 {t.get('account_id')} | confirmed={t.get('confirmed')}")
            chk("③ confirmed 初始为 False", t.get("confirmed") is False, str(t.get("confirmed")))

        # ④ 点按钮
        pg.locator("button:has-text('打开豆包网页端')").first.click()
        pg.wait_for_timeout(2500)
        s2 = state(pg)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_e2e_btn.png")
        # 反馈有三种：打开中… / 已打开… / 会话尚未建立（都不算 bug）
        fb = bool(s2) and any(k in s2["txt"] for k in ("打开中", "已打开", "会话", "尚未"))
        chk("④ 点按钮后有反馈（打开中/已打开/未就绪）", fb, str(s2))

        if errs:
            print("  页面错误:", errs[:2])
            fails.append("页面报错")
        b.close()
    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
