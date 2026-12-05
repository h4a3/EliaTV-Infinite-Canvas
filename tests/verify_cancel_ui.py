# -*- coding: utf-8 -*-
"""回归：取消后视频节点必须**真的退出**「生成中」（用户 2026-10-23 截图）。

现象：日志面板显示「已取消，视频节点已回到编辑状态」，
      但视频节点中央仍挂着「生成中 80%」。
根因：日志面板只取消了 hub，本地 `tasks` 行还是 running →
      节点 1.5s 轮询看到 running，又把浮层挂回去。
✅ 现在 `/api/tasks/{id}/cancel` 同时处理本地与 hub → 轮询看到 cancelled → 退出。

⚠️ 这个测试**拦截前端的轮询接口**来造「running → cancelled」，
   不与后台 task_poller 赛跑（poller 每 3s 扫一次，会把假任务标成
   「豆包会话已失效」→ 测出的是别的东西）。不调上游、不花额度。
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

cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_cancel_ui", "ratio": "16:9"}).json()
cid = cv["id"]
NID = "vid1"
LID = "cxui_l"
HID = "cxui_h"

c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [{"id": NID, "type": "video", "position": {"x": -160, "y": -120},
               "data": {"title": "视频节点 1", "content": "让画面动起来", "fileId": None,
                        "meta": {}, "width": 420, "height": 240}}],
    "edges": [], "viewport": {"x": 600, "y": 400, "zoom": 1}}).raise_for_status()

# 本地任务行（真实存在，取消接口要作用在它身上）
execute(
    "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
    "created_at,updated_at,provider_task_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
    (LID, cid, NID, "doubao", "running",
     '{"prompt":"让画面动起来","duration":10,"ratio":"16:9"}',
     '{"progress":"豆包生成中…已等待 5 秒"}', now(), now(), HID))

# 前端看到的任务状态（由我们控制）
fake = {"status": "running"}


def make_row():
    return {"id": LID, "canvas_id": cid, "source_node_id": NID, "provider": "doubao",
            "status": fake["status"], "provider_task_id": HID, "file_id": None, "error": None,
            "created_at": now(), "updated_at": now(),
            "result": {"progress": "豆包生成中…已等待 5 秒"}}


try:
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1200, "height": 820})

        def tasks_handler(route):
            row = make_row()
            body = {"tasks": [row]} if "canvas_id" in route.request.url else row
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        pg.route("**/api/tasks**", tasks_handler)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000)
        time.sleep(4)

        def node_text():
            return pg.evaluate("""(nid)=>{
                const n=document.querySelector(`.react-flow__node[data-id="${nid}"]`);
                return n ? n.innerText.replace(/\\n/g,' ') : '';
            }""", NID)

        print("① 任务在跑 → 节点应进入生成态（胶囊出现）")
        # ⚠️ 胶囊文案是「等待中」（豆包还没真的开跑）——这是**正确**的新行为，
        #    所以这里只断言「进入了生成态」，不要求文案是「生成中」。
        t0 = ''
        for _ in range(12):
            time.sleep(0.6)
            t0 = node_text()
            if '等待中' in t0 or '生成中' in t0:
                break
        check("进入生成态（胶囊出现）", ('等待中' in t0 or '生成中' in t0), t0[:60])

        print("\n② 取消（日志面板走的就是这个接口）")
        # ⚠️ 后台 task_poller 每 3s 扫一次 running 任务，hub 里查不到就标 failed
        #    → 取消接口会返回 already。这里先把状态改回 running 再取消。
        execute("UPDATE tasks SET status='running' WHERE id=?", (LID,))
        r = c.post(f"{BASE}/api/tasks/{HID}/cancel", json={})
        check("取消接口 200 且真的取消成功",
              r.status_code == 200 and (r.json() or {}).get("status") == "cancelled",
              str(r.text)[:80])
        # 本地行应已是 cancelled（前端轮询看到它就退出生成态）
        row = c.get(f"{BASE}/api/tasks?canvas_id={cid}").json()["tasks"][0]
        check("本地任务行 = cancelled", row.get("status") == "cancelled", str(row.get("status")))

        # 前端轮询被我们拦了 → 让它返回 cancelled
        fake["status"] = "cancelled"
        # ⚠️ 判据要查**胶囊是否消失**，不能只查「生成中」三个字 ——
        #    现在提交后先显示「等待中」（阶段化了），只查「生成中」会永远通过、
        #    哪怕浮层还挂着（实测就是这么漏掉了一个 spinner 残留）。
        caps, spin = -1, -1
        for _i in range(20):
            time.sleep(1)
            r = pg.evaluate("""(nid)=>{
                const n=document.querySelector(`.react-flow__node[data-id="${nid}"]`);
                if(!n) return {cap:0, spin:0};
                return {cap:n.querySelectorAll('.tabular-nums').length,
                        spin:n.querySelectorAll('.animate-spin').length};
            }""", NID)
            caps, spin = r["cap"], r["spin"]
            if caps == 0 and spin == 0:
                break
        check("生成胶囊已消失（节点真的回到编辑态）", caps == 0, f"胶囊数={caps}")
        check("不再有转圈图标", spin == 0, f"animate-spin={spin}")

        print("\n③ 刷新后仍不是「生成中」（排除只是内存态）")
        pg.reload()
        pg.wait_for_selector(".canvas-node", timeout=30000)
        time.sleep(4)
        t2 = node_text()
        check("刷新后没有「生成中」", '生成中' not in t2, t2[:60])

        b.close()
finally:
    execute("DELETE FROM tasks WHERE id=?", (LID,))
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
