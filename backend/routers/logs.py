# -*- coding: utf-8 -*-
"""实时日志接口：统一日志 SSE。"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ..log_bus import history_for_canvas, stream_events

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get("/events")
async def log_events(canvas_id: str = ""):
    """实时日志 SSE。

    `canvas_id` 非空时：只推这个画布的「豆包 / 视频日志」，
    系统与访问日志仍全局推（用户 2026-10-21：「一个画布一个视频日志」）。
    """
    return StreamingResponse(
        stream_events(canvas_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/history")
async def log_history(canvas_id: str, limit: int = 300):
    """某个画布的历史生成日志（落库的，重启/刷新后仍可看）。"""
    return {"logs": history_for_canvas(canvas_id, max(1, min(limit, 1000)))}
