# -*- coding: utf-8 -*-
"""自动恢复因 hub 重启而丢失的视频生成任务。

机制：
- 周期性扫描 DB 中因“hub 中未找到该任务（hub 可能重启过）”而失败的近期任务；
- 如果源视频节点仍存在，且该节点当前没有 queued/running 任务，就自动重新提交生成；
- 新任务会继续绑定原视频节点，生成完成后节点自动回填视频。
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta

from .db import execute, query, query_one
from .log_bus import publish
from .routers.generate import GenerateIn, generate_video

_RECOVER_KEY = "hub 中未找到该任务（hub 可能重启过）"
_SCAN_INTERVAL_SEC = 30.0
_MAX_AGE_HOURS = 6


async def _recover_once() -> int:
    rows = query(
        "SELECT * FROM tasks WHERE status='failed' AND file_id IS NULL "
        "AND (error LIKE ? OR error LIKE ?) ORDER BY updated_at DESC",
        (f"%{_RECOVER_KEY}%", "%hub 可能重启过%"),
    )
    now = datetime.now()
    recovered = 0
    for t in rows:
        try:
            updated = datetime.fromisoformat(t["updated_at"])
        except (TypeError, ValueError):
            continue
        if now - updated > timedelta(hours=_MAX_AGE_HOURS):
            continue
        # 已恢复/手动处理过的不再重复提交
        if t["error"] and "已恢复" in t["error"]:
            continue
        # 节点必须仍然存在
        node = query_one(
            "SELECT id FROM nodes WHERE id=? AND canvas_id=?",
            (t["source_node_id"], t["canvas_id"]),
        )
        if not node:
            continue
        # 同一节点已有进行中任务则跳过，避免重复生成
        active = query_one(
            "SELECT id FROM tasks WHERE source_node_id=? AND status IN ('queued','running') "
            "AND id<>?",
            (t["source_node_id"], t["id"]),
        )
        if active:
            execute("UPDATE tasks SET error=? WHERE id=?",
                    (f"已恢复（同一节点已有任务 {active['id']}）", t["id"]))
            continue
        try:
            p = json.loads(t["params"] or "{}")
        except json.JSONDecodeError:
            continue
        body = GenerateIn(
            canvas_id=t["canvas_id"],
            source_node_id=t["source_node_id"],
            provider=t["provider"],
            prompt=p.get("prompt", ""),
            duration=int(p.get("duration", 10)),
            ratio=p.get("ratio", "16:9"),
            model=p.get("model", ""),
            ref_file_ids=p.get("ref_file_ids", []),
        )
        try:
            new_task = await generate_video(body)
        except Exception as exc:
            publish("系统", "error", f"自动恢复任务 {t['id']} 失败: {str(exc)[:200]}")
            continue
        execute("UPDATE tasks SET error=? WHERE id=?",
                (f"已自动恢复为新任务 {new_task['id']}", t["id"]))
        publish("系统", "ok",
                f"已自动恢复丢失任务 {t['id']} → 新任务 {new_task['id']}，绑定原视频节点继续生成")
        recovered += 1
    return recovered


async def auto_recover_loop() -> None:
    """后台循环，每 30 秒扫描一次。"""
    await asyncio.sleep(5)  # 等服务启动完成
    while True:
        try:
            n = await _recover_once()
            if n:
                publish("系统", "ok", f"本轮自动恢复 {n} 个丢失的视频任务")
        except Exception:
            pass
        await asyncio.sleep(_SCAN_INTERVAL_SEC)
