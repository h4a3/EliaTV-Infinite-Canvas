# -*- coding: utf-8 -*-
"""验证「等你确认」状态：胶囊里的「打开豆包网页端」按钮（用户 2026-10-18）。

形态（最终版）：
  节点上不另起横幅，**保留生成遮罩**，胶囊里显示
  `等你确认` + [打开豆包网页端]（悬停才出现，位置 = 原「取消」按钮）
  点按钮 → 打开豆包会话页 → 胶囊下方出现明确反馈

⚠️ Playwright 的 route 是**后注册先匹配** → open_confirm 的 mock 必须放在最后。
⚠️ Tailwind v4 的 getComputedStyle 返回 **oklch** 不是 rgb，断言别写 rgb。
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

HUB_MSG = "⏸ 等你确认：豆包要求先确认参数，已弹出网页，请在其中回复「确认」或「开始生成」"


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_nc", "ratio": "16:9"}).json()
    cid = cv["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": [{"id": "v1", "type": "video", "position": {"x": -300, "y": -180},
                   "data": {"title": "测试视频", "content": "一个港口夕阳的镜头",
                            "meta": {"touched": True}, "width": 320, "height": 320}}],
        "edges": [], "viewport": {"x": 600, "y": 420, "zoom": 0.9}, "baseRevision": 0,
    }).raise_for_status()
    fails = []

    def chk(n, ok, d=""):
        print(f"  {n} →", "✓" if ok else f"✗ {d}")
        if not ok:
            fails.append(n)

    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=2)
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
            pg.goto(f"{BASE}/index.html?v={int(time.time())}")
            pg.wait_for_timeout(400)
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".react-flow", timeout=30000)
            pg.wait_for_timeout(4000)

            # ① 无「取消」按钮
            cancels = pg.evaluate(
                "()=>[...document.querySelectorAll('button')].filter(b=>b.textContent.trim()==='取消').length")
            chk("① 页面无「取消」按钮", cancels == 0, f"仍有 {cancels} 个")

            # mock：hub 任务处于「等你确认」
            hub_body = ('{"tasks":[{"id":"hub_t1","account_id":"acc01",'
                        '"conversation_id":"conv_123","message":"' + HUB_MSG + '"}]}')
            pg.route("**/api/hub/tasks*", lambda r: r.fulfill(
                status=200, content_type="application/json", body=hub_body))
            pg.route("**/api/tasks*", lambda r: r.fulfill(
                status=200, content_type="application/json",
                body='{"tasks":[{"id":"tk1","provider":"doubao","status":"running",'
                     '"source_node_id":"v1","provider_task_id":"hub_t1",'
                     '"result":{"account_id":"acc01"}}]}'))
            # ⚠️ open_confirm 必须**最后**注册（后注册先匹配）
            pg.route("**/api/hub/tasks/*/open_confirm", lambda r: r.fulfill(
                status=200, content_type="application/json",
                body='{"ok":true,"conversation_id":"conv_123",'
                     '"message":"已打开豆包网页"}'))
            pg.reload()
            pg.wait_for_timeout(400)
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".react-flow", timeout=30000)
            pg.wait_for_timeout(5000)

            # ② 遮罩胶囊显示「等你确认」
            body = pg.evaluate("()=>document.body.innerText")
            chk("② 显示「等你确认」", "等你确认" in body, body[-160:])

            # ③ 胶囊里有「打开豆包网页端」按钮
            btn = pg.locator("button", has_text="打开豆包网页端")
            chk("③ 有「打开豆包网页端」按钮", btn.count() > 0, f"count={btn.count()}")

            # ④ 按钮在**胶囊内**（不是另起的横幅）
            in_cap = pg.evaluate("""()=>{
              const b=[...document.querySelectorAll('button')]
                .find(x=>x.textContent.includes('打开豆包网页端'));
              if(!b) return false;
              let n=b.parentElement;
              return !!(n && n.querySelector('.tabular-nums'));
            }""")
            chk("④ 按钮在「生成中…」那个胶囊里", in_cap)

            # ⑤ 没有另起的橙色横幅
            orange = pg.evaluate(
                "()=>[...document.querySelectorAll('div')].filter(d=>"
                "d.className.includes('amber-500/10')).length")
            chk("⑤ 未另起橙色警示横幅", orange == 0, f"仍有 {orange} 个")

            if btn.count():
                btn.first.click(force=True)
                pg.wait_for_timeout(1500)
                body2 = pg.evaluate("()=>document.body.innerText")
                chk("⑥ 点击后有明确反馈", "已打开豆包网页" in body2, body2[-160:])
                pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_confirm_button.png")

            print("页面错误:", errs[:2])
            if errs:
                fails.append("报错: " + errs[0])
            b.close()
    finally:
        c.delete(f"{BASE}/api/canvases/{cid}")

    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
