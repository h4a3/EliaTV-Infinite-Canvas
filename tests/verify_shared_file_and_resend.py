# -*- coding: utf-8 -*-
"""回归：① 删节点不能把「被多个节点共用」的文件标记删除
        ② 视频生成「已送达豆包」后**不允许回退旧版协议重发**

背景（用户 2026-10-23 报障）：
  · 「豆包生成视频重复给两个对话框发送了两段提示词」
      → 新版协议 POST 已 200（提示词已进豆包），只是没解析到 conversation_id，
        抛的 V2SubmitError 却被上层当成「可以回退」→ 旧版 /samantha
        **又开一个会话、把提示词再发一遍**。
  · 「AI 生成的图片节点数据被清除了」
      → 删节点时无条件 `UPDATE files SET deleted_at=...`，
        而 `preset-frame-start/end`（首帧/尾帧）是**跨画布共享**的同一份文件
        → 删一个节点，40 个节点全裂图。

本测试不需要真的连豆包：直接构造异常，验证 runner 会不会第二次发。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from backend import db  # noqa: E402
from backend.hub import runner, video_v2  # noqa: E402

ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


# ══ ① delivered 标记 ═════════════════════════════════════════════════════
print("① V2SubmitError 的 delivered 标记")

e1 = video_v2.V2SubmitError("boom")
check("默认 delivered=False（= 没送达，允许回退）", e1.delivered is False)
e2 = video_v2.V2SubmitError("boom", delivered=True)
check("显式 delivered=True", e2.delivered is True)


print("\n② runner 只在 delivered=False 时回退旧版")

_orig_v2 = runner._generate_v2
_orig_v1 = runner._generate_v1
calls = {"v1": 0}


async def _fake_v2_delivered(*a, **kw):
    """模拟：提示词已送达豆包但没有 conversation_id"""
    calls["v1"] = 0
    raise video_v2.V2SubmitError("SSE_ACK 未返回有效 conversation_id", delivered=True)


async def _fake_v2_not_delivered(*a, **kw):
    """模拟：HTTP 非 200，确定没送达"""
    calls["v1"] = 0
    raise video_v2.V2SubmitError("新版协议提交失败 (502)", delivered=False)


async def _fake_v1(*a, **kw):
    calls["v1"] += 1
    raise RuntimeError("旧版协议被调用了（不该发生）")


import asyncio  # noqa: E402

runner._generate_v2 = _fake_v2_delivered
runner._generate_v1 = _fake_v1
try:
    asyncio.run(runner.generate_video_ex(
        None, prompt="让画面动起来", duration=10, ratio="16:9", model="seedance_v2.0"))
except video_v2.V2SubmitError:
    pass
except Exception:
    pass
check("已送达 → **不回退**旧版（不重复发）", calls["v1"] == 0, f"v1 调用 {calls['v1']} 次")

runner._generate_v2 = _fake_v2_not_delivered
try:
    asyncio.run(runner.generate_video_ex(
        None, prompt="让画面动起来", duration=10, ratio="16:9", model="seedance_v2.0"))
except Exception:
    pass
check("未送达 → 允许回退旧版", calls["v1"] == 1, f"v1 调用 {calls['v1']} 次")

runner._generate_v2 = _orig_v2
runner._generate_v1 = _orig_v1


# ══ ③ 共用文件不被误删 ══════════════════════════════════════════════════
print("\n③ 删节点不隐藏「仍被其它节点引用」的文件")

db.init()
from backend.routers import canvases  # noqa: E402

check("preset-* 永不隐藏", canvases._should_hide_file("preset-frame-start") is False)
check("普通文件可以隐藏", canvases._should_hide_file("abc123") is True)
check("空 id 不隐藏", canvases._should_hide_file("") is False)

from backend.db import query, query_one  # noqa: E402

# 找一个被多个存活节点共用的文件
rows = query("""
  SELECT file_id, COUNT(*) AS refs FROM nodes
  WHERE deleted_at IS NULL AND file_id IS NOT NULL AND file_id <> ''
  GROUP BY file_id HAVING refs > 1 ORDER BY refs DESC LIMIT 1
""")
if rows:
    fid = rows[0]["file_id"]
    refs = rows[0]["refs"]
    nodes = query("SELECT id FROM nodes WHERE file_id=? AND deleted_at IS NULL", (fid,))
    nid = nodes[0]["id"]
    used = canvases._fids_used_by_others({fid}, {nid})
    check(f"共用文件 {fid[:12]}（{refs} 个节点）删 1 个后仍算「在用」",
          fid in used, f"used={bool(used)}")
    all_ids = {n["id"] for n in nodes}
    used2 = canvases._fids_used_by_others({fid}, all_ids)
    check("全部引用节点都删掉后才算「可隐藏」", fid not in used2)
else:
    print("   （库里没有共用文件，跳过）")


# ══ ④ 全库体检：不该存在「被引用却已删除」的文件 ════════════════════════
print("\n④ 全库体检")
bad = query("""
  SELECT f.id, COUNT(n.id) AS refs FROM files f
  JOIN nodes n ON n.file_id = f.id AND n.deleted_at IS NULL
  WHERE f.deleted_at IS NOT NULL GROUP BY f.id
""")
check("没有「被存活节点引用却已标记删除」的文件", len(bad) == 0,
      f"发现 {len(bad)} 个: {[b['id'] for b in bad][:5]}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
