# -*- coding: utf-8 -*-
"""DeepSeek **API 接入**：对话、连通性测试、分镜 Skill。

⚠️ 2026-10-21：按用户要求**删除全部 DeepSeek 网页端功能**
   （Playwright 登录的网页版账号管理 / 网页版对话 / 网页版识图 / 网页版项目）。
   现在只保留 API 方式：设置里填 Base URL / Key / 模型名即可。
"""
from __future__ import annotations

import asyncio
import base64
import json
import traceback
import re
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import (PROFILES_DIR, execute, new_id, now, query, query_one,
                  get_setting, set_setting)
from ..log_bus import publish

router = APIRouter(prefix="/api/deepseek", tags=["deepseek"])



class NewSkill(BaseModel):
    """「创建为 Skill」的入参（工具条里的那个按钮）。

    ⚠️⚠️ 这个模型以前**根本没有定义**，而 `create_skill(payload: NewSkill)` 用了它。
       因为文件顶部有 `from __future__ import annotations`，注解只是字符串，
       导入时不报错 —— 但 FastAPI 注册路由时解析不出来，
       **整个 `POST /api/skill` 路由静默消失**（请求落到静态挂载 → 405），
       同时 `/openapi.json` 直接 500。
    """

    name: str = ""
    content: str = ""


class ChatIn(BaseModel):
    account_id: str
    prompt: str
    canvas_id: str | None = None
    project_id: str | None = None
    new_chat: bool = False
    use_skill: bool = False
    model_type: str = "expert"
    # 直接随消息附带图片（DeepSeek 网页端识图）：[{name, mime, b64}]
    images: list[dict] | None = None
    # 外接对话模型分流：`custom:<id>` 走用户自己的 OpenAI 兼容 API，
    # 留空（或 doubao/deepseek）才走下面的 DeepSeek 网页端通道。
    # 之前前端传了 model 但入参没这个字段 → 被静默丢弃，所有对话都掉进
    # DeepSeek 分支，外接模型在文本节点上调不通。
    model: str | None = None
    # 对话栏里用户**点选**的 Skill 文件路径（用户 2026-10-18）。
    # ⚠️ 语义是「白名单」而不是「叠加」：传了空数组 = 一个都没选 → **不注入任何** Skill；
    #   传 None（不传这个字段）= 沿用旧行为，注入设置里全部启用的 Skill（文本节点那条路）。
    #   这样对话栏能精确控制「这次对话用哪个 Skill」，不影响既有调用方。
    skill_paths: list[str] | None = None
    # Skill 使用场景：`chat` = 对话栏（通用对话，不套视频提示词模板）；
    # 留空 = 文本节点那条路（沿用 Seedance 2.0 视频提示词的输出约束）。
    skill_mode: str = ""


@router.post("/api-test")
async def api_test():
    """测试 API Key 是否可用（发一个 1-token 的最小请求）。"""
    import httpx

    cfg = get_setting("deepseek", {}) or {}
    key = (cfg.get("api_key") or "").strip()
    if not key:
        raise HTTPException(400, "尚未填写 API Key")
    base = (cfg.get("api_base") or "https://api.deepseek.com").rstrip("/")
    model = cfg.get("api_model") or "deepseek-chat"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1},
            )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"无法连接：{exc}") from exc
    if r.status_code != 200:
        raise HTTPException(502, f"{r.status_code}：{r.text[:200]}")
    return {"ok": True, "model": model}


def _configured_skills() -> list[dict]:
    """设置里配置的 Skill 列表；兼容早期的单个 skill_path。

    ⚠️⚠️ **路径要重定位**（2026-10-25 项目改名时踩到）：
    `deepseek.skills[].path` 是**存进 DB 的绝对路径**，
    仓库一改名/换盘符 → 指向不存在的文件 → **Skill 注入静默失效**
    （`Path(sk["path"]).read_text()` 读不到 → 跳过，不报错）。
    ✅ 这里统一走 `settings_api._rebase()` 重定位到当前仓库。
    """
    from .settings_api import _rebase  # 局部导入，避免循环依赖
    cfg = get_setting("deepseek", {}) or {}
    items = cfg.get("skills")
    out: list[dict] = []
    if isinstance(items, list) and items:
        for it in items:
            if isinstance(it, dict) and (it.get("path") or "").strip():
                p = _rebase(it["path"].strip())
                out.append({"name": (it.get("name") or "").strip() or Path(p).stem,
                            "path": p, "enabled": it.get("enabled", True)})
    elif (cfg.get("skill_path") or "").strip():
        p = _rebase(cfg["skill_path"].strip())
        out.append({"name": Path(p).stem, "path": p, "enabled": True})
    # ⚠️ 不再有 default 兜底：用户把所有 Skill 关掉时就应该什么都不注入。
    # 之前这里会在列表为空时强行塞入内置 SKILL.md，导致「停止启用」形同虚设。
    return [x for x in out if x.get("enabled", True)]


def _inject_skill(prompt: str, account_id: str = "",
                  skill_paths: list[str] | None = None,
                  skill_mode: str = "") -> str:
    """把 Skill 规范拼到提示词前面（网页端与 API 两种接入方式共用）。

    ⚠️⚠️ 三个关键点（用户 2026-10-18 实测后定的）：
    ① **按调用方指定的 skill 注入**，不再无脑注入「设置里全部启用的」。
       对话栏里用户只选了某一个 Skill，就把那一个的正文给模型；
       不指定时才退回旧行为（全量注入，供文本节点「引擎」那条路用）。
    ② **尾部指令按 skill 类型走**。原来硬编码「Seedance 2.0 视频提示词、
       不超过 200 字」，那是给**生图/视频** skill 用的；
       对话栏里可能挂的是任意 skill（写作、剧本、分镜…），
       一律套那条指令会让 agent 只吐 200 字视频提示词、答非所问。
    ③ **长度上限收敛**：skill 正文可能有几万字，全量拼进去会撑爆上下文，
       超长时按字符截断并明确告知模型「已截断」。
    """
    if skill_paths is not None:
        # 指定模式：只注入调用方点选的那几个（可能一个都没选→ 不注入）
        allow = {p.strip() for p in skill_paths if (p or "").strip()}
        skills = [s for s in _configured_skills() if s["path"] in allow]
        if not allow:
            return prompt          # 明确「一个都没选」→ 保持原样，不退回全量
    else:
        skills = _configured_skills()

    if not skills:
        if skill_paths is None:
            publish("DeepSeek", "info", "未配置任何 Skill，未注入", account_id=account_id or None)
        return prompt

    MAX_CHARS = 24000          # 单条 skill 正文上限（超出截断）
    blocks: list[str] = []
    used: list[str] = []
    for sk in skills:
        p = Path(sk["path"])
        if not p.exists():
            publish("DeepSeek", "warn", f"Skill 文件不存在，已跳过：{p}",
                    account_id=account_id or None)
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        truncated = False
        if len(text) > MAX_CHARS:
            text = text[:MAX_CHARS] + f"\n\n（内容过长，已截断至前 {MAX_CHARS} 字）"
            truncated = True
        blocks.append(f"# Skill：{sk['name']}\n{text}")
        used.append(f"{sk['name']}({len(text)}字{'，已截断' if truncated else ''})")
    if not blocks:
        return prompt
    publish("DeepSeek", "ok", f"已注入 Skill：{'、'.join(used)}",
            account_id=account_id or None)

    # ── 尾部指令 ────────────────────────────────────────────────────
    # `skill_mode` 由调用方给（对话栏传 'chat' / 文本节点传 'video'）。
    # chat=通用对话：让模型按 skill 正常干活，别自作主张只吐一段提示词。
    if skill_mode == "chat":
        tail = (
            "请以上述 Skill 规范为准来完成下面这件事。\n"
            "输出要求：直接给出最终结果，不要输出「我已阅读规范」这类前言、"
            "不要复述规范原文、不要给方案分析或操作建议。\n\n"
        )
    else:
        tail = (
            "请严格按照上述 Seedance 2.0 提示词规范，"
            "只输出最终可直接用于视频生成的提示词本身，"
            "不要输出任何解释、方案分析、表格、操作建议或多余文字。\n"
            "提示词必须简短：1-3 句话，总长度不超过 200 字。\n"
            "不要使用真实人名/IP 名，用角色/场景描述代替。\n"
            "避免可能触发审核的内容，例如写实人脸特写、版权角色、商标、水印。\n\n"
        )

    return "\n\n=====\n\n".join(blocks) + "\n\n---\n\n" + tail + "用户需求：\n" + prompt


async def _chat_via_custom_model(model_id: str, prompt: str,
                                images: list[dict] | None) -> dict:
    """走设置 → 外接模型里配置的 OpenAI 兼容 API（kind==='chat'）。

    文本节点「引擎」下拉里选外接模型时走这里；
    与 `_chat_via_api`（DeepSeek 官方 API）是并列的两条路。
    """
    import httpx

    from .. import custom_models

    cfg = custom_models.find(f"custom:{model_id}")
    if not cfg:
        raise HTTPException(404, f"外接模型不存在：{model_id}")
    if cfg.get("kind") != "chat":
        raise HTTPException(400, f"模型「{cfg.get('name')}」不是对话模型（kind={cfg.get('kind')}）")

    base = (cfg.get("base_url") or "").rstrip("/")
    key = (cfg.get("api_key") or "").strip()
    name = cfg.get("model") or cfg.get("name") or ""
    if not base or not key or not name:
        raise HTTPException(400, f"外接模型「{cfg.get('name')}」配置不完整（需要 Base URL / API Key / 模型名）")

    # 文本节点允许附带图片（图片反推 / 带图对话），按 OpenAI 多模态格式组织
    content: object = prompt
    if images:
        parts: list[dict] = [{"type": "text", "text": prompt}]
        for im in images:
            b64 = im.get("b64") or ""
            if not b64:
                continue
            mime = im.get("mime") or "image/png"
            parts.append({"type": "image_url",
                          "image_url": {"url": f"data:{mime};base64,{b64}"}})
        content = parts

    try:
        async with httpx.AsyncClient(timeout=180) as client:
            r = await client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": name, "messages": [{"role": "user", "content": content}],
                      "stream": False},
            )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"无法连接外接模型「{cfg.get('name')}」：{exc}") from exc
    if r.status_code != 200:
        raise HTTPException(502, f"外接模型「{cfg.get('name')}」返回 {r.status_code}：{r.text[:300]}")
    data = r.json()
    text = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
    usage = data.get("usage") or {}
    publish("外接模型", "ok", f"「{cfg.get('name')}」调用完成",
            used=usage.get("total_tokens"))
    return {"text": text, "mode": "custom", "model": name,
            "model_id": model_id, "usage": usage}


@router.post("/chat")
async def chat(body: ChatIn):
    prompt = body.prompt.strip()
    if not prompt:
        raise HTTPException(400, "消息不能为空")
    # Skill 注入放在分流之前：网页端与 API 两种接入方式都生效。
    # ⚠️ 对话栏会传 skill_paths（它自己选中的那几个）+ skill_mode='chat'；
    #    文本节点那条路不传 → 注入设置里全部启用的（保持旧行为不变）。
    prompt = _inject_skill(prompt, body.account_id,
                           skill_paths=body.skill_paths,
                           skill_mode=body.skill_mode)

    # ── 外接对话模型分流 ────────────────────────────────────────────
    # `model` 形如 `custom:<id>` 时走用户自己的 OpenAI 兼容 API（设置 → 外接模型
    # 里添加的 kind==='chat'）。这是文本节点「引擎」下拉里选外接模型的落地路径。
    if (body.model or "").startswith("custom:"):
        return await _chat_via_custom_model(body.model.split(":", 1)[1], prompt, body.images)

    # ⚠️ 2026-10-21：按用户要求**删除全部 DeepSeek 网页端功能**，
    #    只保留 API 接入（设置 → DeepSeek 里填 Base URL / Key / 模型名）。
    _cfg = get_setting("deepseek", {}) or {}
    if (_cfg.get("api_key") or "").strip():
        return await _chat_via_api(prompt)
    # 没有 DeepSeek 官方 Key → 退到「外接模型」里的对话模型
    # （用户实际就是这么配的：DeepSeek 是作为 custom:<id> 加进来的）
    from .. import custom_models as _cm
    _cands = [m for m in _cm.list_models() if m.get("kind") == "chat"]
    if not _cands:
        raise HTTPException(400, "尚未配置可用的对话模型：请到「设置 → 模型与账号」"
                                 "添加一个对话模型，或填写 DeepSeek API Key")
    _deep = [m for m in _cands if "deepseek" in str(m.get("model") or "").lower()]
    _pick = (_deep or _cands)[0]
    publish("DeepSeek", "info", f"使用外接对话模型：{_pick.get('name') or _pick.get('model')}")
    return await _chat_via_custom_model(_pick["id"], prompt, body.images)


@router.post("/skill")
async def create_skill(payload: NewSkill):
    """把一段提示词落成 Skill 文件并登记到设置（LibTV 工具条里的「创建为 Skill」）。

    Skill 是**文件 + 设置项**两份东西：文件在 `data/skills/<name>.md`，
    设置 `deepseek.skills[]` 里存 {name, path, enabled}，发送时才注入提示词。
    """
    name = (payload.name or "").strip()
    content = (payload.content or "").strip()
    if not name or not content:
        raise HTTPException(400, "name 与 content 必填")
    d = PROFILES_DIR.parent / "skills"
    d.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|\r\n]+', "_", name).strip() or "skill"
    path = d / f"{safe}.md"
    path.write_text(f"# {name}\n\n{content}\n", encoding="utf-8")
    cfg = get_setting("deepseek", {}) or {}
    skills = cfg.get("skills") or []
    if not isinstance(skills, list):
        skills = []
    skills = [s for s in skills if not (isinstance(s, dict) and s.get("path") == str(path))]
    skills.append({"name": name, "path": str(path), "enabled": True})
    cfg["skills"] = skills
    set_setting("deepseek", cfg)
    return {"ok": True, "name": name, "path": str(path)}


@router.get("/skill")
async def skill():
    """列出设置里配置的 Skill（兼容旧 skill_path），并标注文件是否存在。

    `desc` 是给列表用的简介（用户 2026-10-18：面板里每行要有一句说明）。
    规则：取正文里**第一段非标题、非列表、非表格**的文字；找不到就留空。
    ⚠️ 每次请求都读文件，但 skill 都是几 KB 的 md，且这个接口只在
       打开面板时调一次，实测无感。没必要为此加缓存层。
    """
    items = []
    for sk in _configured_skills():
        p = Path(sk["path"])
        exists = p.exists()
        desc = ""
        if exists:
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
                for raw in text.splitlines():
                    line = raw.strip()
                    if not line or line.startswith(("#", "-", "|", ">", "---")):
                        continue
                    if line.startswith(("name:", "description:", "version:")):
                        continue
                    desc = line if len(line) <= 60 else line[:60] + "…"
                    break
            except Exception:
                desc = ""
        items.append({**sk, "exists": exists,
                      "size": (p.stat().st_size if exists else 0),
                      "desc": desc})
    return {"skills": items}
