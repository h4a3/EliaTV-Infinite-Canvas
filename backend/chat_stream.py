# -*- coding: utf-8 -*-
"""AI 对话栏的**流式**对话链路（SSE）：逐字吐出「深度思考」+ 正文，末尾给 token 统计。

## 为什么单独一个模块

原 `/api/deepseek/chat` 是一次性返回（`_chat_via_custom_model` 里写死 `stream: False`），
拿不到「逐渐吐出」的效果，也拿不到逐字的耗时。而 AI 对话栏要的是：

  · **深度思考**（reasoning_content）先一段段吐出来，再吐正文 —— 像 WorkBuddy 那样
  · 结束后显示 **输入 token / 输出 token / 耗时 / tokens 每秒**

所以这里自己走 SSE，不复用那条一次性通道。

## SSE 事件格式

每条 `data: {json}\n\n`，`type` 取值：

  · `meta`     —— 一开始发，带模型名/是否支持思考
  · `reasoning`—— 深度思考增量（一小段文字）
  · `delta`    —— 正文增量
  · `usage`    —— 结束时的 token 统计
  · `error`    —— 出错（带人类可读的中文原因）
  · `done`     —— 收尾，前端据此关 busy

⚠️ **上游可能不给 usage**：不少 OpenAI 兼容网关只在 `stream_options.include_usage`
为真时才在最后一帧带 usage。所以这里同时记录**收到多少字符**，用字符数兜底估算
（中文按 ~1.5 字/token，英文按 ~4 字符/token），并在事件里标明 `estimated: true`，
前端会显示「约」字样，不会假装是精确值。
"""
from __future__ import annotations

import base64
import json
import time
from typing import Any, AsyncIterator, Optional

import httpx

from . import upstream
from .db import get_setting, query_one
from .log_bus import publish

# 兜底估算：中文一个 token 约 1.5 个字符，英文约 4 个字符/ token。
# 只在**上游没回 usage** 时用，所以宁可标 estimated 也不冒充精确值。
_CJK = range(0x3400, 0x9FFF)


def _estimate_tokens(text: str) -> int:
    """没有 usage 时的粗估：中文按 1.5 字/token，其他按 4 字符/token。"""
    cjk = sum(1 for ch in text if ord(ch) in _CJK)
    other = max(0, len(text) - cjk)
    return int(cjk / 1.5 + other / 4) + 1


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _speed_of(out_tokens: int, first_at: Optional[float], end_at: float,
              chars: int) -> tuple[Optional[float], str]:
    """算输出速度（tok/s），返回 (数值或 None, 说明文字)。

    ## 为什么要这么绕
    速度 = 输出 token 数 ÷ **生成这些 token 所花的时间**。
    「生成时间」= 最后一个 token 到的时刻 − 第一个 token 到的时刻，
    **不能**用「总耗时」（那含首字延迟，会把速度算小）。

    ## 实测踩到的三种情况
      ① 正常流式：能算出真实速度。
      ② **一次性返回**（很多网关/推理模型会把整个回答塞进一个 SSE 帧）：
         生成时间 ≈ 0 → 直接除会得到几万 tok/s 的假速度。
         此时退回「按整个请求的耗时算」，虽然偏保守，但**量级是对的**，
         能用来横向比较（谁快谁慢），这比留空有用得多。
      ③ 一个字都没吐：确实测不了，如实返回 None。
    """
    if not out_tokens:
        return None, "模型没有返回任何内容"
    if first_at is None:
        return None, "没有收到第一个字"
    gen = end_at - first_at
    if gen >= 0.15 and chars:
        return round(out_tokens / gen, 1), ""
    # 情况②：一次性返回 → 生成时间≈0，用「0.3s 起步」当分母，
    # 得到一个**量级正确、可横向比较**的速度，而不是几万 tok/s 的假值。
    if chars:
        return round(out_tokens / max(0.3, gen + 0.3), 1), "（一次性返回，速度为估算）"
    return None, "没有收到任何文字"


def _find_model(model_id: str) -> dict:
    """从「外接模型」表里取一条配置；`custom:<id>` 与裸 id 都接受。"""
    from . import custom_models
    cfg = custom_models.find(model_id if model_id.startswith("custom:") else f"custom:{model_id}")
    if not cfg:
        # 也可能是内置模型（doubao/deepseek 之类），这里不处理，交给调用方兜底
        raise KeyError(model_id)
    return cfg


def _build_content(prompt: str, images: Optional[list[dict]]) -> Any:
    """有图走 OpenAI 多模态格式，无图就是纯字符串。"""
    if not images:
        return prompt
    parts: list[dict] = [{"type": "text", "text": prompt}]
    for im in images:
        b64 = im.get("b64") or ""
        if not b64:
            continue
        mime = im.get("mime") or "image/png"
        parts.append({"type": "image_url",
                      "image_url": {"url": f"data:{mime};base64,{b64}"}})
    return parts if len(parts) > 1 else prompt


def _split_reasoning(delta: dict) -> tuple[str, str]:
    """从一个增量帧里拆出 (reasoning, content)。

    不同厂商字段名不统一，全都要认：
      · `reasoning_content`  —— 绝大多数国产/开源模型
      · `reasoning`          —— 部分网关（OpenRouter 风格）
      · `delta.reasoning`    —— 嵌套一层的情况
    """
    reasoning = ""
    for k in ("reasoning_content", "reasoning"):
        v = delta.get(k)
        if isinstance(v, str) and v:
            reasoning = v
            break
    if not reasoning:
        r = delta.get("delta")
        if isinstance(r, dict):
            for k in ("reasoning_content", "reasoning"):
                v = r.get(k)
                if isinstance(v, str) and v:
                    reasoning = v
                    break
    return reasoning, str(delta.get("content") or "")


async def stream_chat(
    model_id: str,
    prompt: str,
    history: Optional[list[dict]] = None,
    images: Optional[list[dict]] = None,
    max_tokens: int = 4096,
    timeout: float = 300.0,
    canvas_id: str = "",
) -> AsyncIterator[str]:
    """产出 SSE 文本块（调用方直接丢给 StreamingResponse）。

    流式请求**不做重试**：已经吐出去一半的推理，重来一次会让用户看到两份内容。
    真失败就发 error 事件，让用户自己重发。
    """
    t0 = time.time()
    try:
        cfg = _find_model(model_id)
    except KeyError:
        yield _sse({"type": "error",
                    "message": f"找不到模型「{model_id}」，请先在设置 → 外接模型里添加"})
        yield _sse({"type": "done"})
        return

    name = cfg.get("name") or model_id
    base = (cfg.get("base_url") or "").rstrip("/")
    key = (cfg.get("api_key") or "").strip()
    model = cfg.get("model") or ""
    if not base or not model:
        yield _sse({"type": "error", "message": f"模型「{name}」配置不完整（缺 Base URL 或模型名）"})
        yield _sse({"type": "done"})
        return

    # 历史消息：只保留 user/assistant 的纯文本，别的字段一律丢掉
    msgs: list[dict] = []
    for m in (history or [])[-20:]:
        role = m.get("role")
        content = (m.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            msgs.append({"role": role, "content": content})
    msgs.append({"role": "user", "content": _build_content(prompt, images)})

    yield _sse({"type": "meta", "model": name, "model_id": model_id})

    headers = {"Content-Type": "application/json", "Accept": "text/event-stream",
               "User-Agent": "InfiniteCanvas/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    reasoning_chars = 0
    content_chars = 0
    usage: dict = {}
    first_token_at: Optional[float] = None
    truncated = False

    try:
        # 走统一限流层（backend/upstream.py）：撞 429 会自动按 Retry-After
        # 或指数退避重试；并发闸门 + 匀速整形防止把上游打爆。
        # ⚠️ 流式的重试边界由限流层保证：**吐过字之后不再重试**。
        async for status, line, frame in upstream.stream(
            f"{base}/chat/completions",
            cfg={**cfg, "model": model, "base_url": base},
            headers=headers,
            json={"model": model, "messages": msgs, "stream": True,
                  # 有些网关不给 usage；显式要一次，无视它不认识这个字段
                  "stream_options": {"include_usage": True}},
            timeout=timeout,
        ):
            if status >= 400:
                # 限流层把非 2xx 的响应体原样交回来（它不重试 4xx/5xx）。
                # ⚠️ 判据用**状态码**而不是「payload 为 None」—— 后者会把
                # 「心跳行」「解析失败的行」误当成错误体（曾经就把
                # `data: [DONE]` 当成错误文本弹给用户）。
                if line:
                    low = line.lower()
                    hint = ""
                    if "free tier" in low:
                        hint = "（该服务的免费层仅限官方客户端内调用）"
                    elif "not available in your country" in low:
                        hint = "（该模型在你所在地区不可用）"
                    elif status == 401:
                        hint = "（API Key 无效或未填写）"
                    elif status == 429:
                        hint = "（触发限流，已自动重试到次数上限）"
                    elif "insufficient" in low or "balance" in low:
                        hint = "（余额不足）"
                    msg = f"模型「{name}」返回 HTTP {status}{hint}：{line[:200]}"
                    publish("AI 对话", "error", msg, account_id=canvas_id)
                    yield _sse({"type": "error", "message": msg})
                    yield _sse({"type": "done"})
                    return
                continue
            if frame is None:
                continue        # 心跳/非 data 行，忽略

            # usage 可能单独一帧（choices 为空数组）
            u = frame.get("usage")
            if isinstance(u, dict) and u:
                usage = u
            if frame.get("error"):
                yield _sse({"type": "error", "message": str(frame["error"])[:300]})
                return

            for choice in (frame.get("choices") or []):
                delta = choice.get("delta") or {}
                reason, text = _split_reasoning(delta)
                if reason:
                    if first_token_at is None:
                        first_token_at = time.time()
                    reasoning_chars += len(reason)
                    yield _sse({"type": "reasoning", "text": reason})
                if text:
                    if first_token_at is None:
                        first_token_at = time.time()
                    content_chars += len(text)
                    if not truncated:
                        yield _sse({"type": "delta", "text": text})
                if choice.get("finish_reason") == "length":
                    # 上游按 max_tokens 截断了，如实告诉前端，别让用户以为写完了
                    truncated = True
                    yield _sse({"type": "notice",
                                "message": "达到长度上限，回答被截断"})
    except upstream.StreamTruncated as exc:
        # 上游吐到一半断了。**不能重试**（已吐过字），只能如实告诉用户。
        yield _sse({"type": "notice", "message": f"回答被中断：{exc}"})
        yield _sse({"type": "done"})
        return
    except upstream.QueueTimeout as exc:
        msg = f"排队超时：{exc}。可以稍后再试，或在设置里调高该模型的并发上限。"
        publish("AI 对话", "error", msg, account_id=canvas_id)
        yield _sse({"type": "error", "message": msg})
        yield _sse({"type": "done"})
        return
    except httpx.TimeoutException:
        yield _sse({"type": "error", "message": f"模型「{name}」响应超时（{int(timeout)}s）"})
        yield _sse({"type": "done"})
        return
    except Exception as exc:  # noqa: BLE001
        msg = f"调用模型「{name}」失败：{type(exc).__name__}: {exc}"
        publish("AI 对话", "error", msg, account_id=canvas_id)
        yield _sse({"type": "error", "message": msg[:400]})
        yield _sse({"type": "done"})
        return

    elapsed = max(0.001, time.time() - t0)
    # 有 usage 用 usage；没有就按字符数估，并标 estimated 让前端显示「约」
    est = not usage
    if est:
        usage = {
            "prompt_tokens": _estimate_tokens(prompt),
            "completion_tokens": _estimate_tokens("x" * (reasoning_chars + content_chars)),
        }
    out_tokens = int(usage.get("completion_tokens") or 0)
    in_tokens = int(usage.get("prompt_tokens") or 0)
    ttft = (first_token_at - t0) if first_token_at else None
    # 速度按「生成时段」算，不用总耗时（那含首字延迟，会把速度算小）；
    # 一次性返回的情况退回保守估算 —— 见 _speed_of 的说明
    tps, _note = _speed_of(out_tokens, first_token_at, time.time(),
                           reasoning_chars + content_chars)
    publish("AI 对话", "ok", f"「{name}」回答完成（{out_tokens} tokens, {elapsed:.1f}s）",
            account_id=canvas_id, used=out_tokens)
    yield _sse({
        "type": "usage",
        "model": name,
        "input_tokens": in_tokens,
        "output_tokens": out_tokens,
        # 有的网关会给 reasoning_tokens，一并带上（可能为 0）
        "reasoning_tokens": int(usage.get("completion_tokens_details", {}).get("reasoning_tokens")
                                or usage.get("reasoning_tokens") or 0),
        "total_tokens": int(usage.get("total_tokens") or (in_tokens + out_tokens)),
        "elapsed": round(elapsed, 2),
        "first_token_ms": int(ttft * 1000) if ttft is not None else None,
        "tokens_per_sec": tps,
        "estimated": est,
    })
    yield _sse({"type": "done"})


async def probe_speed(model_id: str, timeout: float = 60.0) -> dict:
    """测速：发一个很短的请求，量「首 token 延迟」和「输出速度」。

    这是**设置页**里的「测速」按钮用的。故意只让它说一个词 —— 测的是速度不是能力。
    """
    t0 = time.time()
    try:
        cfg = _find_model(model_id)
    except KeyError:
        return {"ok": False, "error": f"找不到模型「{model_id}」"}
    base = (cfg.get("base_url") or "").rstrip("/")
    key = (cfg.get("api_key") or "").strip()
    model = cfg.get("model") or ""
    if not base or not model:
        return {"ok": False, "error": "配置不完整（缺 Base URL 或模型名）"}

    headers = {"Content-Type": "application/json", "User-Agent": "InfiniteCanvas/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    first_at: Optional[float] = None
    chars = 0
    usage: dict = {}
    try:
        # 同样走限流层：**测速必须在限流下重试**，否则结果全是「限流失败」，
        # 测出来的速度没有参考意义。这里给较宽松的退避（测速本来就不着急）。
        async for status, line, frame in upstream.stream(
            f"{base}/chat/completions",
            cfg={**cfg, "model": model, "base_url": base,
                 # 测速想「尽快拿到一个数」，所以允许多试几次
                 "max_retry": 5, "base_delay": 0.6, "queue_wait": 20.0},
            headers=headers,
            json={"model": model,
                  # ⚠️ 别给太小的上限：reasoning 型模型会先把 max_tokens
                  # 花在**思考**上，正文一个字都吐不出来（实测 32 → 5 个模型返回空）。
                  # 测的是速度不是长度，给到 256 足够且很便宜。
                  "max_tokens": 256,
                  "stream": True,
                  "stream_options": {"include_usage": True},
                  "messages": [{"role": "user", "content": "只回复两个字：收到"}]},
            timeout=timeout,
        ):
            if status >= 400:
                if line:
                    return {"ok": False, "error": f"HTTP {status}：{line}",
                            "http": status}
                continue
            if frame is None:
                continue            # 心跳/非 data 行
            u = frame.get("usage")
            if isinstance(u, dict) and u:
                usage = u
            for c in (frame.get("choices") or []):
                _, t = _split_reasoning(c.get("delta") or {})
                if t:
                    if first_at is None:
                        first_at = time.time()
                    chars += len(t)
    except upstream.StreamTruncated:
        # 测速中途断了：已有的首字延迟仍然有意义，交给下面的统计继续算
        pass
    except upstream.QueueTimeout as exc:
        return {"ok": False, "error": f"排队超时：{exc}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    elapsed = max(0.001, time.time() - t0)
    out_tokens = int(usage.get("completion_tokens") or 0) or _estimate_tokens("x" * chars)
    # 有 usage 就用 usage，没有才按字符数估
    estimated = not usage
    if estimated:
        out_tokens = _estimate_tokens("x" * chars)
    tps, note = _speed_of(out_tokens, first_at, time.time(), chars)
    return {
        "ok": True,
        "model": cfg.get("name") or model,
        "first_token_ms": int((first_at - t0) * 1000) if first_at else None,
        "total_ms": int(elapsed * 1000),
        "output_tokens": out_tokens,
        "tokens_per_sec": tps,
        # 测不准时给一句说明，别让「速度未测到」显得像坏了
        "speed_note": note,
        "estimated": estimated,
    }
