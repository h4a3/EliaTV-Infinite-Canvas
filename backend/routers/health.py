# -*- coding: utf-8 -*-
"""配置自检接口：设置页「配置检查」用。

`GET /api/health/selfcheck` —— 一次性返回所有检查项（见 backend/selfcheck.py）。
"""
from __future__ import annotations

from fastapi import APIRouter

from .. import hub_client
from ..db import get_setting
from ..selfcheck import run_selfcheck

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("/selfcheck")
async def selfcheck():
    """跑一遍全部检查。

    ⚠️ 豆包状态用 hub 的进程内直连拿；hub 不可用时**不要**让整个接口 500 ——
    自检本身挂了，用户会以为是配置有问题（反而更难排查）。
    """
    hub_state = {}
    try:
        r = await hub_client.hub_request("GET", "/api/state")
        if r.status_code == 200:
            hub_state = r.json() or {}
    except Exception:  # noqa: BLE001
        hub_state = {}
    defaults = get_setting("defaults") or {}
    return await run_selfcheck(hub_state=hub_state, default_models=defaults)
