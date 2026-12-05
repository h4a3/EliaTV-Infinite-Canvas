# -*- coding: utf-8 -*-
"""设置读写：豆包 hub 地址 / DeepSeek 分镜 skill 路径。"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

from ..db import get_setting, set_setting

router = APIRouter(prefix="/api/settings", tags=["settings"])

# ⚠️⚠️ **路径必须按代码位置动态算，不能写死盘符**（2026-10-25 项目改名时踩到）：
#   写死 `E:\EliaTV-Infinite-Canvas\...` 的话，仓库一换目录/换盘符，
#   Skill 注入就静默找不到文件（`skill_path` 指向不存在的路径，不报错）。
#   ✅ 用 `Path(__file__)` 反推 —— 仓库搬到哪都跟着走。
_ROOT = Path(__file__).resolve().parents[2]      # 仓库根
_ASSETS = _ROOT / "backend" / "assets"

DEFAULTS = {
    "hub": {"base_url": "http://127.0.0.1:8100/hub"},
    "deepseek": {
        # 单份分镜 Skill（提示词规范总表）
        "skill_path": str(_ASSETS / "skill" / "SKILL.md"),
        # 内置 Skill 目录（前端「Skill」面板按文件名列目录 → 用它拼绝对路径）
        "skills_dir": str(_ASSETS / "skills"),
    },
    # ⚠️ 用户 2026-10-21：视频生成「自动核对参数」开关。
    #   默认**关闭** —— 自动给豆包发消息会被判人机验证、账号风控（历史踩坑），
    #   所以必须用户主动打开才生效。
    "video": {"auto_confirm_params": False},
    # ── 桌面端（Electron）专属设置 ──
    # close_behavior：点右上角关闭按钮时的行为
    #   "ask"  = 每次弹窗问「最小化到托盘 / 直接退出」
    #   "tray" = 直接最小化到系统托盘，不退出
    #   "quit" = 直接退出应用（**默认**，用户 2026-10-25：「关闭过后是彻底关闭」）
    #   无论选哪种，关闭前都会**先保存画布**。
    "desktop": {"close_behavior": "quit"},
}


class SettingIn(BaseModel):
    value: dict


def _rebase(path: str) -> str:
    """把**仓库换过目录**后残留的旧绝对路径重定位到当前仓库。

    ⚠️ 背景（2026-10-25 项目改名 `E:\\Infinite-canvas` → `E:\\EliaTV-Infinite-Canvas`）：
    `deepseek.skills[].path` / `skill_path` 是**存进 DB 的绝对路径**，
    仓库一搬目录就指向不存在的文件 → Skill 注入**静默失效**（不报错，只是不生效）。
    ✅ 命中 `assets/skills/` / `assets/skill/` 片段的一律按当前仓库重算。
    """
    if not path:
        return path
    s = path.replace("\\", "/")
    # ⚠️ 顺序敏感：先长后短（`assets/skills/` 必须在 `assets/skill/` 前面）
    for sub, base in (
        ("assets/skills/", _ASSETS / "skills"),
        ("assets/skill/", _ASSETS / "skill"),
        ("data/skills/", _ROOT / "data" / "skills"),
    ):
        idx = s.rfind(sub)
        if idx >= 0:
            return str((base / s[idx + len(sub):]).resolve())
    return path


def _rebase_deepseek(cfg: dict) -> dict:
    out = dict(cfg)
    if isinstance(out.get("skill_path"), str):
        out["skill_path"] = _rebase(out["skill_path"])
    if isinstance(out.get("skills"), list):
        out["skills"] = [
            {**sk, "path": _rebase(sk.get("path", ""))} if isinstance(sk, dict) else sk
            for sk in out["skills"]
        ]
    return out


@router.get("")
async def read_settings():
    data = {}
    for key, default in DEFAULTS.items():
        stored = get_setting(key) or {}
        merged = {**default, **stored}
        if key == "deepseek":
            merged = _rebase_deepseek(merged)
        data[key] = merged
    return data


@router.put("/{key}")
async def write_setting(key: str, body: SettingIn):
    stored = get_setting(key) or {}
    stored.update(body.value)
    # ⚠️ 存回去之前也重定位一次：别把旧目录的绝对路径又写进 DB
    if key == "deepseek":
        stored = _rebase_deepseek(stored)
    set_setting(key, stored)
    return get_setting(key)
