# -*- coding: utf-8 -*-
"""回归：视频节点的**进度阶段**必须分两段（用户 2026-10-23）。

用户原话：「点击生成直接提示"生成中"加进度条，改成前面先显示"等待中"，
等到确定给豆包输入开始生成，再开始"生成中"」。

本测试**拦截** hub 的任务查询接口，精确模拟豆包的两种状态，不调上游、不花额度：
  ① 豆包回参数确认卡 → 胶囊应显示「等你确认」，**且不带百分比**
     （旧实现会出现「等你确认 21%」这种自相矛盾的画面）
  ② 用户已确认、豆包开跑   → 胶囊应显示「生成中 XX%」

顺带覆盖：全员风控时**失败卡片必须出现**（此前因 TaskBadge 轮询提前 return
而永久停摆，失败卡片从来不显示 → 用户「没有任何提醒」）。
"""
import json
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

cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_stage", "ratio": "16:9"}).json()
cid = cv["id"]
NID = "sv"
LID = "stage_l"
HID = "stage_hub"

c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [{"id": NID, "type": "video", "position": {"x": -170, "y": -130},
               "data": {"title": "视频节点", "content": "让画面动起来", "fileId": None,
                        "meta": {}, "width": 420, "height": 260}}],
    "edges": [], "viewport": {"x": 620, "y": 400, "zoom": 1}}).raise_for_status()

# 造一条「在跑」的任务，并挂上 hub 任务 id（前端会按它去查 hub 状态）
execute(
    "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
    "created_at,updated_at,provider_task_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
    (LID, cid, NID, "doubao", "running",
     '{"prompt":"让画面动起来","duration":10,"ratio":"16:9"}',
     '{"progress":"豆包生成中…已等待 3 秒"}', now(), now(), HID))

hub_state = {"message": "⏸ 等你确认：豆包要求先确认参数才能开始生成。", "confirmed": False}

try:
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1300, "height": 900})

        hub_hits = [0]

        def hub_handler(route):
            hub_hits[0] += 1
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"ok": True, "task": {
                              "id": HID, "account_id": "acc02", "confirmed": hub_state["confirmed"],
                              "message": hub_state["message"], "status": "running"}}))

        # ⚠️ 还要拦**前端自己的任务轮询**：否则后台 task_poller 会把我们造的
        #    假任务标成「豆包会话已失效」→ 节点直接进失败态 → 根本没有胶囊。
        def tasks_handler(route):
            url = route.request.url
            row = {"id": LID, "canvas_id": cid, "source_node_id": NID, "provider": "doubao",
                   "status": "running", "provider_task_id": HID, "file_id": None, "error": None,
                   "created_at": now(), "updated_at": now(),
                   "result": {"progress": hub_state["message"]}}
            if "canvas_id" in url:
                body = {"tasks": [row]}
            else:
                body = row
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        pg.route("**/api/tasks**", tasks_handler)
        pg.route("**/api/hub/task/**", hub_handler)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000)
        time.sleep(3.5)

        def capsule():
            return pg.evaluate("""(nid)=>{
                const n=document.querySelector(`.react-flow__node[data-id="${nid}"]`);
                const ov=n&&n.querySelector('.tabular-nums');
                return ov? ov.textContent.trim() : '';
            }""", NID)

        print("① 豆包回参数确认卡")
        # 等到胶囊出现
        cap = ''
        for _ in range(24):
            time.sleep(0.7)
            cap = capsule()
            # ⚠️ 要等「等你确认」出现（提交后先显示「等待中」是**正确**的，
            #    豆包回确认卡要等一次 hub 查询）
            if '等你确认' in cap:
                break
        check("胶囊出现了", bool(cap), repr(cap))
        check("显示「等你确认」", '等你确认' in cap, repr(cap))
        check("**不带百分比**（不是「等你确认 21%」）",
              '%' not in cap, repr(cap))

        print("\n② 用户已确认、豆包开跑")
        hub_state["message"] = "豆包生成中…已等待 8 秒"
        hub_state["confirmed"] = True
        cap2 = ''
        for _ in range(25):
            time.sleep(0.7)
            cap2 = capsule()
            if '生成中' in cap2 and '%' in cap2:
                break
        check("切成「生成中 XX%」", '生成中' in cap2 and '%' in cap2, repr(cap2))
        check("百分比从豆包真的开跑才开始", cap2 != '', repr(cap2))

        print("\n③ 任务失败 → 三角形失败卡片必须出现（带原因）")
        failed = {"id": LID, "canvas_id": cid, "source_node_id": NID, "provider": "doubao",
                  "status": "failed", "provider_task_id": HID, "file_id": None,
                  "error": "所有豆包账号都处于风控隔离中（最早约 12 分钟后自动恢复），已停止本次生成以免长时间空等。",
                  "created_at": now(), "updated_at": now(), "result": {"progress": ""}}

        def failed_handler(route):
            url = route.request.url
            if "canvas_id" in url:
                body = {"tasks": [failed]}
            else:
                body = failed
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        pg.unroute("**/api/tasks**")
        pg.route("**/api/tasks**", failed_handler)
        # ⚠️ 要等够：节点轮询 3s 一轮、TaskBadge 1.5s 一轮，
        #    失败卡片是 TaskBadge 检测到失败后才上报的 → 实测第 5 秒才出现。
        card = {}
        for _i in range(14):
            time.sleep(1)
            card = pg.evaluate("""(nid)=>{
                const n=document.querySelector(`.react-flow__node[data-id="${nid}"]`);
                if(!n) return {found:false};
                const tri=n.querySelector('svg[class*="triangle-alert"]');
                const txt=n.innerText;
                return {found:!!tri, hasReason: txt.includes('风控隔离'),
                        text: txt.replace(/\\n/g,' | ').slice(0,160)};
            }""", NID)
            if card.get("found"):
                break
        check("出现三角形失败卡片", card.get("found") is True, str(card.get("text"))[:110])
        check("卡片上能看到失败原因", card.get("hasReason") is True, str(card.get("text"))[:110])

        print("\n④ 画布节点上也要有「确定生成」按钮（点一下就把确认发给豆包）")
        hub_state["message"] = "⏸ 等你确认：豆包要求先确认参数才能开始生成。"
        hub_state["confirmed"] = False
        called = []

        def tasks_handler2(route):
            row = {"id": LID, "canvas_id": cid, "source_node_id": NID, "provider": "doubao",
                   "status": "running", "provider_task_id": HID, "file_id": None,
                   "error": None, "created_at": now(), "updated_at": now(),
                   "result": {"progress": hub_state["message"]}}
            body = {"tasks": [row]} if "canvas_id" in route.request.url else row
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        def confirm_handler(route):
            called.append(route.request.url)
            route.fulfill(status=200, content_type="application/json", body='{"ok": true}')

        pg.unroute("**/api/tasks**")
        pg.route("**/api/tasks**", tasks_handler2)
        pg.route("**/api/hub/tasks/*/confirm_params", confirm_handler)
        pg.reload()
        pg.wait_for_selector(".canvas-node", timeout=30000)
        # ⚠️ 轮询等按钮出现，别用固定 sleep：
        #    节点轮询 3s 一轮、TaskBadge 1.5s 一轮，hub 查通才算得出 needsConfirm。
        node_btn = None
        for _i in range(20):
            time.sleep(0.6)
            node_btn = pg.query_selector('button[title="把确认发给豆包，任务正式开始生成"]')
            if node_btn:
                break
        check("节点胶囊里有「确定生成」按钮", node_btn is not None)
        if not node_btn:
            print("   诊断:", pg.evaluate("() => { const n = document.querySelector('.react-flow__node'); return n ? n.innerText.replace(/\\n/g,' | ').slice(0,140) : 'no node'; }"))
            print("   hub 路由命中次数:", hub_hits[0])
        if node_btn:
            node_btn.click()
            time.sleep(2.5)
            check("点了之后调 confirm_params（把确认发给豆包）",
                  len(called) >= 1 and HID in called[0], str(called[:1]))
            fb = pg.evaluate("() => { const n = document.querySelector('.react-flow__node'); return n ? n.innerText : ''; }")
            check("节点上有「已发送确认」的反馈", '已发送确认' in fb, fb[:90])

        b.close()
finally:
    execute("DELETE FROM tasks WHERE id=?", (LID,))
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
