# -*- coding: utf-8 -*-
"""回归：日志面板里必须有「确定生成」按钮（用户 2026-10-24 报障）。

用户原话：「生成视频的视频日志只出现了取消生成按钮，没有确定生成按钮，
导致我无法给豆包发送确认信息」＋「不需要打开豆包网页端并确认，
只需要我们在画布里面自己点击按钮就可以发送信息了」。

背景：豆包带参考图提交时**不会直接开跑**，而是先回一张参数确认卡，
必须有人把「确认」发回去。后端 `confirm_params` 本来就实现了「用户点按钮
→ 代发一条确认消息」（后台自动发会被判人机验证，所以只做用户主动点这条路），
但**前端两个入口都没接上**：
  · 视频节点胶囊里的 `onOpenConfirm` prop 根本没被渲染（2026-10-21 删按钮时删过头了）；
  · 日志面板的「生成」按钮只在**非运行态**才出现，而任务正等确认时是 running
    → 只剩「取消生成」→ 用户完全没法发确认（用户 2026-10-24 报障）。

本测试：
  ① 造一条「视频日志」条目（带 hub 任务 id）→ 打开日志面板
  ② 断言面板里出现「确定生成」按钮
  ③ 点它 → 断言确实调了 `POST /api/hub/tasks/{hubTaskId}/confirm_params`
     （拦截接口，不真的给豆包发消息）
  ④ 断言给出了明确反馈文案

⚠️ 绝不能自动代填「确认」——会被豆包判人机验证、账号风控。
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import httpx  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from backend import db  # noqa: E402
from backend.db import execute, now  # noqa: E402

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=30)
ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


db.init()

cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_logbtn", "ratio": "16:9"}).json()
cid = cv["id"]
HID = "logbtn_hub"

# 画布上放一个节点（浏览器要等到 .canvas-node 出现）
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [{"id": "n1", "type": "video", "position": {"x": -160, "y": -120},
               "data": {"title": "视频节点", "content": "让画面动起来", "fileId": None,
                        "meta": {}, "width": 420, "height": 240}}],
    "edges": [], "viewport": {"x": 600, "y": 400, "zoom": 1}}).raise_for_status()

# 一条「视频日志」条目（source='视频日志' 就是豆包给的参数确认清单）
execute(
    "INSERT INTO task_logs(canvas_id,task_id,source,level,message,ts,created_at) "
    "VALUES(?,?,?,?,?,?,?)",
    (cid, HID, "视频日志", "video",
     "我将基于图片1生成一条猫咪阳台暖阳氛围的动态视频，请先确认以下参数：\n"
     "模型 | Seedance 2.0 Fast\n时长 | 10 秒\n比例 | 16:9 横屏",
     "20:54:38", now()))

try:
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        called = []

        def confirm_handler(route):
            called.append(route.request.url)
            route.fulfill(status=200, content_type="application/json",
                          body='{"ok": true}')

        pg.route("**/api/hub/tasks/*/confirm_params", confirm_handler)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000)
        time.sleep(3)

        print("① 打开实时运行日志面板")
        pg.click('button[title="实时运行日志"]')
        time.sleep(2.5)

        print("② 面板里应出现「确定生成」")
        btn = pg.query_selector('button[title*="把确认发给豆包"]')
        check("按钮存在", btn is not None)
        if btn:
            txt = pg.evaluate("""()=>{
                const b=[...document.querySelectorAll('button')].find(x=>(x.title||'').includes('把确认发给豆包'));
                return b? b.innerText.trim() : '';
            }""")
            check("按钮文案是「确定生成」", '确定生成' in txt, repr(txt))

            print("\n③ 点它 → 应调 confirm_params（把确认发给豆包）")
            btn.click()
            time.sleep(2.5)
            check("调用了 confirm_params", len(called) >= 1, str(called[:1]))
            check("用的是这条日志的 hub 任务 id", called and HID in called[0],
                  str(called[:1]))

            print("\n④ 给出明确反馈")
            msg = pg.evaluate("""()=>{
                const n=document.body.innerText;
                const i=n.indexOf('已发送确认');
                return i>=0? n.slice(i, i+60) : '';
            }""")
            check("面板上有「已发送确认…」的反馈", '已发送确认' in msg, repr(msg[:50]))

        b.close()
finally:
    execute("DELETE FROM task_logs WHERE canvas_id=?", (cid,))
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
