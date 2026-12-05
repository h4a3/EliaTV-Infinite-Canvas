# -*- coding: utf-8 -*-
"""回归：取消任务必须**同时**落到本地 tasks 表（用户 2026-10-23）。

现象：日志面板显示「已取消，视频节点已回到编辑状态」，但视频节点仍挂着「生成中 80%」。

根因：日志面板只调了 hub 的 `/api/hub/tasks/{hubTaskId}/cancel`，
      本地 `tasks` 行还是 `running` → 视频节点 1.5s 轮询看到 running，
      又把「生成中」挂回去。
✅ 现在 `/api/tasks/{id}/cancel` 接受**本地 id 或 hub 的 provider_task_id**，
   一次处理两边。
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import httpx  # noqa: E402

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=30)
ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


from backend import db  # noqa: E402
from backend.db import execute, now, query_one  # noqa: E402

db.init()

stamp = str(int(time.time() * 1000))[-8:]
LID = f"cx_l_{stamp}"
HID = f"cx_h_{stamp}"
CANVAS = "unittest_cancel"

execute(
    "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
    "created_at,updated_at,provider_task_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
    (LID, CANVAS, "n1", "doubao", "running", "{}", "{}", now(), now(), HID))


def status_of(local_id):
    r = query_one("SELECT status FROM tasks WHERE id=?", (local_id,))
    return (r or {}).get("status")


try:
    print("① 用 **hub 任务 id** 取消（日志面板走的就是这条路）")
    r = c.post(f"{BASE}/api/tasks/{HID}/cancel", json={})
    check("接口 200", r.status_code == 200, str(r.text)[:80])
    time.sleep(0.3)
    st = status_of(LID)
    check("本地 tasks 行已置 cancelled", st == "cancelled", f"status={st}")

    print("\n② 重复取消 → 幂等")
    r2 = c.post(f"{BASE}/api/tasks/{HID}/cancel", json={})
    check("再次调用仍 200", r2.status_code == 200)
    check("标记为 already", (r2.json() or {}).get("already") is True, str(r2.text)[:80])

    print("\n③ 用 **本地任务 id** 取消（原有语义保留）")
    LID2 = f"cx_l2_{stamp}"
    execute(
        "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
        "created_at,updated_at,provider_task_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (LID2, CANVAS, "n2", "doubao", "running", "{}", "{}", now(), now(), None))
    r3 = c.post(f"{BASE}/api/tasks/{LID2}/cancel", json={})
    check("接口 200", r3.status_code == 200)
    check("本地行已 cancelled", status_of(LID2) == "cancelled", status_of(LID2))

    print("\n④ 不存在的 id → 404")
    r4 = c.post(f"{BASE}/api/tasks/does_not_exist_{stamp}/cancel", json={})
    check("返回 404", r4.status_code == 404, f"HTTP {r4.status_code}")
finally:
    execute("DELETE FROM tasks WHERE canvas_id=?", (CANVAS,))

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
