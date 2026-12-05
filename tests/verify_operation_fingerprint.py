# -*- coding: utf-8 -*-
"""回归：请求体指纹（`client_op_hash`）与幂等准入。

对齐 BeefTV 的 `ClientOperationHash`：同 `client_op_id` 但请求体不同 → 409，
而不是静默返回上一次的任务（那样用户会以为新参数生效了）。

⚠️ 本测试**不调上游、不消耗额度**：直接对 `operation_fingerprint` /
   `admit_operation` 做单元验证，只在库里临时插一行再删掉。
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from backend import db  # noqa: E402
from backend.db import execute, now, query_one  # noqa: E402
from backend.routers import generate as G  # noqa: E402

db.init()
ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


print("① operation_fingerprint 的确定性")
a = {"prompt": "猫", "duration": 5, "ratio": "16:9"}
b = {"ratio": "16:9", "duration": 5, "prompt": "猫"}      # 键顺序不同
c2 = {"prompt": "狗", "duration": 5, "ratio": "16:9"}     # 内容不同
d = {"prompt": "猫", "duration": 10, "ratio": "16:9"}     # 时长不同

check("同样内容、不同键序 → 同一指纹", G.operation_fingerprint(a) == G.operation_fingerprint(b))
check("提示词不同 → 不同指纹", G.operation_fingerprint(a) != G.operation_fingerprint(c2))
check("时长不同 → 不同指纹", G.operation_fingerprint(a) != G.operation_fingerprint(d))
check("输出是 64 位 hex", len(G.operation_fingerprint(a)) == 64)


print("\n② admit_operation")
op = f"unittest_{int(time.time()*1000)}"
tid = f"ut_{int(time.time()*1000) % 10**8}"
fp_old = G.operation_fingerprint({"prompt": "旧参数"})
fp_new = G.operation_fingerprint({"prompt": "新参数"})

# 没有记录 → 放行
check("首次提交 → 返回 None（放行）", G.admit_operation(op, fp_old) is None)

# 造一条已受理的任务
execute(
    "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
    "created_at,updated_at,client_op_id,client_op_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
    (tid, "unittest", "n1", "doubao", "queued", "{}", "{}", now(), now(), op, fp_old))

try:
    hit = G.admit_operation(op, fp_old)
    check("同 id 同指纹 → 命中既有任务", bool(hit) and hit["id"] == tid)

    from fastapi import HTTPException
    try:
        G.admit_operation(op, fp_new)
        check("同 id 不同指纹 → 409", False, "没有抛异常")
    except HTTPException as exc:
        check("同 id 不同指纹 → 409", exc.status_code == 409, f"HTTP {exc.status_code}")
        body = exc.detail if isinstance(exc.detail, dict) else {}
        check("409 带 operation_conflict 码", body.get("code") == "operation_conflict",
              str(body.get("code")))

    # 老数据（没有指纹）→ 按命中处理，避免升级后误判冲突
    execute("UPDATE tasks SET client_op_hash=NULL WHERE id=?", (tid,))
    hit2 = G.admit_operation(op, fp_new)
    check("老数据无指纹 → 按命中（不误报冲突）", bool(hit2) and hit2["id"] == tid)
finally:
    execute("DELETE FROM tasks WHERE id=?", (tid,))

left = query_one("SELECT id FROM tasks WHERE client_op_id=?", (op,))
check("测试数据已清理", left is None)

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
