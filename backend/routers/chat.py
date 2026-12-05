# -*- coding: utf-8 -*-
"""AI 对话栏的流式对话接口（SSE）与测速接口。

挂在 `/api/chat`，与 `/api/deepseek/chat` 并列 —— 后者是一次性返回、
面向文本节点的旧通道，这里是 AI 对话栏用的逐字通道。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..chat_stream import probe_speed, stream_chat
from ..custom_models import list_models
from ..log_bus import publish

router = APIRouter(prefix="/api/chat", tags=["chat"])


class StreamIn(BaseModel):
    """一条流式请求。

    `model` 形如 `custom:<id>`（设置 → 外接模型里添加的对话模型）。
    `history` 只用 user/assistant 的纯文本，历史帧里的 reasoning 不重放。

    ⚠️ `skill_paths`（用户 2026-10-18）：对话栏里用户**点选**的 Skill 文件路径。
       语义是「白名单」：传了（含空数组）就**只**注入这些；
       传 null = 不注入。走 `/api/deepseek/chat` 时是同样的约定。
    """
    model: str
    prompt: str
    history: list[dict] | None = None
    images: list[dict] | None = None
    max_tokens: int = 4096
    canvas_id: str = ""
    skill_paths: list[str] | None = None


@router.post("/stream")
async def chat_stream(body: StreamIn):
    """SSE 逐字返回：meta → reasoning* → delta* → usage → done。

    ⚠️ 一定要带 `X-Accel-Buffering: no`：不加的话 nginx/部分代理会**攒着不发**，
    表现就是「一直转圈最后一次性全出来」，逐字效果全没了。
    """
    prompt = (body.prompt or "").strip()
    if not prompt:
        raise HTTPException(400, "消息不能为空")
    if not body.model:
        raise HTTPException(400, "没有选择模型")

    # ── Skill 注入（用户 2026-10-18：让 agent 真正读到 skill 内容）────────
    # ⚠️⚠️ 之前**这条链路完全没有注入 Skill** —— 前端选了什么 Skill、
    #    输入框里那个【Skill：xxx】标签，都只是给人看的，模型压根没拿到规范正文。
    #    这里复用 deepseek.py 的 `_inject_skill`（同一份注入逻辑，不复制第二套）。
    #
    #    `skill_mode='chat'` 很关键：对话栏可能挂任意 skill（写作/剧本/分镜…），
    #    必须走通用对话的尾部指令；默认那套「只输出 200 字视频提示词」
    #    是给文本节点生图/生视频用的，套到这里 agent 只会答非所问。
    if body.skill_paths:
        from .deepseek import _inject_skill
        before = len(prompt)
        prompt = _inject_skill(prompt, "", skill_paths=body.skill_paths,
                               skill_mode="chat")
        if len(prompt) > before:
            publish("Chat", "ok", f"已按 Skill 规范注入（+{len(prompt) - before} 字）")

    return StreamingResponse(
        stream_chat(body.model, prompt, body.history, body.images,
                    max_tokens=body.max_tokens, canvas_id=body.canvas_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                 "X-Accel-Buffering": "no"},
    )


@router.get("/models")
async def chat_models():
    """AI 对话栏的模型清单：按 chat / image / video 三类分组。

    数据源就是用户自己的「外接模型」表（**不内置任何来源**），
    每条带上最近一次测速结果，前端列表右侧就能显示速度。
    """
    from ..model_usage_store import read_all
    speeds = read_all()
    out: dict[str, list] = {"chat": [], "image": [], "video": []}
    for m in list_models():
        mid = m.get("id") or ""
        kind = m.get("kind") or "chat"
        sp = speeds.get(f"custom:{mid}") or speeds.get(mid) or {}
        row = {
            "id": f"custom:{mid}",
            "model": m.get("model") or mid,
            "name": m.get("name") or mid,
            "kind": kind,
            "speed": sp or None,
        }
        if kind in out:
            out[kind].append(row)
        else:
            out["chat"].append(row)
    return out


class SpeedIn(BaseModel):
    model: str


@router.get("/upstream-stats")
async def upstream_stats():
    """限流状态（设置页「外接模型」那块展示用）。

    返回两段：
      · `limiters` —— Python 侧限流层按 `base_url#model` 的状态：
        并发 x/y、冷却剩余秒数、最近限流次数。
      · `hub` —— 豆包账号池的额度/冷却（hub 侧**独立**一套限流，
        不经过 Python 限流层：它走进程内 ASGI 直连，见 hub_client）。
    """
    from .. import upstream
    from ..hub_client import hub_request
    out = {"limiters": upstream.stats().get("limiters", []), "hub": {}}
    try:
        st = await hub_request("GET", "/api/state")
        if st.status_code < 400:
            accounts = st.json().get("accounts") or []
            out["hub"] = {
                "available": sum(1 for a in accounts if a.get("available")),
                "total": len(accounts),
                "accounts": [{
                    "id": a.get("id"),
                    "nickname": a.get("nickname"),
                    "status": a.get("status"),
                    "available": a.get("available"),
                    "quota_remaining": a.get("quota_remaining"),
                    "quota_limit": a.get("quota_limit"),
                    "cooldown_remaining": a.get("cooldown_remaining"),
                    "cooldown_reason": a.get("cooldown_reason"),
                } for a in accounts],
            }
    except Exception as exc:  # noqa: BLE001
        out["hub"] = {"error": str(exc)[:200]}
    return out


@router.post("/upstream-reset")
async def upstream_reset():
    """清空限流状态（设置页「重置限流状态」按钮）。

    只清 Python 侧的（并发冷却、计数）。豆包账号池的冷却由 hub 自己管
    （到期自动 sweep 恢复），这里刻意不去动它 —— 手动放行一个还在冷却的
    账号只会让豆包再封一次。
    """
    from .. import upstream
    n = len(upstream.stats().get("limiters", []))
    upstream.reset_all()
    return {"ok": True, "cleared": n}


@router.post("/speed")
async def chat_speed(body: SpeedIn):
    """测速：首 token 延迟 + 输出速度。设置页的「测速」按钮打这个。"""
    if not body.model:
        raise HTTPException(400, "没有指定模型")
    r = await probe_speed(body.model)
    if r.get("ok"):
        # 存起来，前端列表下次拉取时就能显示
        from ..model_usage_store import record
        record(body.model, r)
        publish("AI 对话", "ok",
                f"「{r.get('model')}」测速：首字 {r.get('first_token_ms')}ms，"
                f"{r.get('tokens_per_sec')} tok/s")
    return r


class SpeedAllIn(BaseModel):
    """一键测速：给一批模型 id（或一个供应商的 base_url），全部测一遍。

    传 `models` 就只测这几个；不传但传了 `base_url` 就测那个供应商下的全部。
    """
    models: list[str] | None = None
    base_url: str | None = None
    kind: str = ""          # 只测某个用途（chat/image/video…），空 = 全测
    timeout: float = 45.0


@router.post("/speed-all")
async def chat_speed_all(body: SpeedAllIn):
    """一次性并发测速，返回按速度排序的结果列表。

    ⚠️ **并发而不是串行**：串行测 10 个模型、每个平均 5s → 要等 50s，
    用户会以为卡死了。用信号量限流（默认 4 路），既能压到十几秒内，
    又不会把对方的并发额度打爆触发限流。
    """
    import asyncio

    from ..custom_models import list_models
    from ..model_usage_store import record

    all_models = list_models()
    targets: list[dict] = []
    if body.models:
        want = set(body.models)
        targets = [m for m in all_models
                   if m.get("id") in want or f"custom:{m.get('id')}" in want]
    elif body.base_url:
        base = body.base_url.rstrip("/")
        targets = [m for m in all_models if (m.get("base_url") or "").rstrip("/") == base]
    else:
        targets = list(all_models)
    if body.kind:
        targets = [m for m in targets if m.get("kind") == body.kind]

    if not targets:
        return {"ok": True, "results": [], "message": "没有需要测速的模型"}

    sem = asyncio.Semaphore(4)

    async def one(m: dict) -> dict:
        key = f"custom:{m.get('id')}"
        async with sem:
            r = await probe_speed(key, timeout=body.timeout)
        if r.get("ok"):
            record(key, r)
        return {"key": key, "name": m.get("name") or m.get("model"),
                "kind": m.get("kind"), **(r or {})}

    results = await asyncio.gather(*(one(m) for m in targets), return_exceptions=True)
    clean: list[dict] = []
    for r in results:
        if isinstance(r, BaseException):
            continue
        clean.append(r)

    # 排序：能测出速度的按速度降序在前，其次按首字延迟升序，
    # 测失败的沉底。**速度是 None 的不要参与比较**（混进去会把排序搞乱）。
    def rank(x: dict) -> tuple:
        if not x.get("ok"):
            return (2, 0.0, 0.0)
        tps = x.get("tokens_per_sec")
        if tps:
            return (0, -float(tps), float(x.get("first_token_ms") or 0))
        return (1, 0.0, float(x.get("first_token_ms") or 0))

    clean.sort(key=rank)
    okn = sum(1 for x in clean if x.get("ok"))
    publish("AI 对话", "ok", f"一键测速完成：{okn}/{len(clean)} 个模型可用")
    return {"ok": True, "results": clean,
            "message": f"测完 {len(clean)} 个，可用 {okn} 个"}
