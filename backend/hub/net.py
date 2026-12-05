# -*- coding: utf-8 -*-
"""网络错误识别与自动重试工具。

只对「本地网络/DNS/连接类」错误重试，内容审核、额度、风控等业务错误绝不重试。
"""
from __future__ import annotations

import asyncio
from typing import Callable

# 命中任一关键词即视为本地网络问题（与提示词、账号无关）
_NETWORK_KEYWORDS = (
    "getaddrinfo failed",
    "cannot connect to host",
    "connect call failed",
    "connection reset",
    "connection refused",
    "connection aborted",
    "name or service not known",
    "server disconnected",
    "ssl:",
    "socket",
    "dns",
    "由本地系统中止网络连接",
    "winerror 1236",
)

DEFAULT_ATTEMPTS = 3
DEFAULT_BACKOFF = (3.0, 6.0, 12.0)


def is_network_error(message: str) -> bool:
    m = str(message or "").lower()
    return any(k in m for k in _NETWORK_KEYWORDS)


def is_connect_stage_error(exc: object) -> bool:
    """是不是「**连接根本没建立起来**」的错误（= 请求一定没送达，重试安全）。

    ⚠️⚠️ 为什么要单独区分（用户 2026-10-23 报「重复发提示词」同源问题）：
      `_NETWORK_KEYWORDS` 里的 `connection reset` / `server disconnected` / `socket`
      既可能是**连接阶段**失败（安全重试），也可能是**请求已经发出去、
      响应读到一半断开**（重试 = 把提示词再发一遍 → 豆包出现两个会话）。

      对付费/非幂等的提交请求，只能重试「连接阶段」这一种：
        ✅ 能重试：DNS 失败、连接被拒、握手失败、连不上主机
        ❌ 不能重试：读到一半断开、响应体读取中断、读超时
    """
    try:  # aiohttp 的类型异常最准
        import aiohttp

        if isinstance(exc, (aiohttp.ClientConnectorError, aiohttp.InvalidURL)):
            return True
        # 这些说明「已经连上并发出去了」
        if isinstance(exc, (aiohttp.ServerDisconnectedError,
                            aiohttp.ClientPayloadError,
                            aiohttp.ClientResponseError)):
            return False
    except Exception:  # noqa: BLE001 - 没有 aiohttp 时退回字符串判断
        pass

    m = str(exc or "").lower()
    # 明确属于「连不上」的说法
    if any(k in m for k in (
        "cannot connect to host", "connect call failed", "connection refused",
        "name or service not known", "getaddrinfo failed", "nodename nor servname",
        "网络连接", "无法连接",
    )):
        # ⚠️ 但「连接被重置/中断」出现在**发出去之后**也说不清 → 一律不放行
        if "reset" in m or "aborted" in m or "disconnected" in m:
            return False
        return True
    return False


async def run_with_retry(
    factory: Callable,
    attempts: int = DEFAULT_ATTEMPTS,
    backoff=DEFAULT_BACKOFF,
    trace=None,
    label: str = "网络请求",
    retry_if=None,
):
    """执行 factory()；仅对网络类异常自动重试，其余异常直接抛出。

    trace 为可选回调 trace(level, text)，用于把重试过程写进实时日志。
    retry_if：更严格的重试判据（如 `is_connect_stage_error`）。
             不传时沿用「宽口径」的 `is_network_error`。

    ⚠️ 带 `no_retry = True` 属性的异常**永不重试** —— 业务上「已经送达上游/
       已经发生了副作用」的失败必须靠这个标记拦住（见 video_v2.V2SubmitError）。
    """
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            return await factory()
        except Exception as exc:  # noqa: BLE001 - 统一在最后一轮抛出
            last_exc = exc
            if getattr(exc, "no_retry", False):
                raise
            ok = (retry_if(exc) if retry_if else is_network_error(str(exc)))
            if attempt >= attempts - 1 or not ok:
                raise
            wait = backoff[min(attempt, len(backoff) - 1)]
            if trace:
                trace(
                    "warn",
                    f"[网络] {label} 失败（{str(exc)[:160]}），"
                    f"{int(wait)} 秒后自动重试（{attempt + 2}/{attempts}）",
                )
            await asyncio.sleep(wait)
    raise last_exc or RuntimeError("网络请求失败")
