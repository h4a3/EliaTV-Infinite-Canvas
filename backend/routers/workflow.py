# -*- coding: utf-8 -*-
"""统一工作流状态：检查 AI 无限画布、豆包 hub、DeepSeek Skill 是否就绪。

⚠️ 2026-10-21：按用户要求删除全部 DeepSeek **网页端**功能 ——
   这里不再统计「网页端本地账号」与「PoW wasm」，只保留 API 侧的 Skill 状态。
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter

from .. import hub_client
from ..db import query
from ..hub_manager import hub_alive

router = APIRouter(prefix="/api/workflow", tags=["workflow"])

ROOT = Path(__file__).resolve().parent.parent.parent
DIST_INDEX = ROOT / "frontend" / "dist" / "index.html"
SKILL = ROOT / "backend" / "assets" / "skill" / "SKILL.md"


@router.get("/status")
async def workflow_status():
    doubao_online = await hub_alive()
    doubao_accounts = []
    if doubao_online:
        try:
            r = await hub_client.hub_request("GET", "/api/state")
            data = r.json()
            doubao_accounts = data.get("accounts", [])
        except Exception:
            doubao_accounts = []
    return {
        "workbench": {
            "name": "AI 无限画布工作流",
            "frontend_ready": DIST_INDEX.exists(),
        },
        "doubao": {
            "online": doubao_online,
            "managed": True,
            "accounts": len(doubao_accounts),
            "available_accounts": sum(1 for a in doubao_accounts if a.get("available")),
        },
        "deepseek": {
            # 网页端已删除：只保留 API 侧的 Skill 状态
            "skill_ready": SKILL.exists(),
        },
    }


@router.get("/accounts")
async def workflow_accounts():
    """统一返回豆包 + DeepSeek 账号列表，便于前端做成一个账号中心。"""
    # ⚠️ DeepSeek 网页端账号已删除，这里只返回豆包账号
    ds_accounts: list = []
    doubao_online = await hub_alive()
    doubao_accounts = []
    if doubao_online:
        try:
            r = await hub_client.hub_request("GET", "/api/state")
            data = r.json()
            doubao_accounts = [{
                "type": "doubao",
                "id": a.get("id"),
                "name": a.get("nickname") or a.get("id"),
                "status": "active" if a.get("available") else ("disabled" if a.get("status") == "disabled" else "unavailable"),
                "quota_remaining": a.get("quota_remaining"),
                "quota_limit": a.get("quota_limit"),
            } for a in data.get("accounts", [])]
        except Exception:
            doubao_accounts = []
    return {"accounts": doubao_accounts + ds_accounts}
