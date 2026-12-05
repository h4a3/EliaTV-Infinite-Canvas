# -*- coding: utf-8 -*-
"""回归：提交/生成的重试语义 —— 「已送达上游就绝不重发」。

覆盖用户 2026-10-23 定的口径：**只重试「连接阶段失败」+ 429**。

  ① `is_connect_stage_error` 的判定对不对
  ② 带 `no_retry` 标记的异常，`run_with_retry` 一次都不重试
  ③ `V2SubmitError` 带 `no_retry=True`，且 `delivered` 语义正确
  ④ `upstream.call(idempotent=False)` 遇 5xx **不重试**
  ⑤ `upstream.call(idempotent=True)` 遇 5xx 仍然重试（chat 等不受影响）
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from backend.hub import net, video_v2  # noqa: E402
from backend import upstream  # noqa: E402

ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


print("① is_connect_stage_error")
connect_stage = [
    "Cannot connect to host api.example.com:443 ssl:default",
    "Connection refused",
    "getaddrinfo failed",
    "Name or service not known",
]
post_send = [
    "Server disconnected",
    "Connection reset by peer",
    "Connection aborted",
    "Response payload is not completed",
]
for m in connect_stage:
    check(f"「{m[:32]}」→ 可重试", net.is_connect_stage_error(Exception(m)) is True)
for m in post_send:
    check(f"「{m[:32]}」→ **不可重试**", net.is_connect_stage_error(Exception(m)) is False)


print("\n② no_retry 标记")


class _NoRetry(Exception):
    no_retry = True


calls = {"n": 0}


async def _factory():
    calls["n"] += 1
    raise _NoRetry("cannot connect to host")   # 文本本身是「可重试」的


try:
    asyncio.run(net.run_with_retry(_factory, attempts=3))
except _NoRetry:
    pass
check("带 no_retry 的异常只跑 1 次", calls["n"] == 1, f"实际 {calls['n']} 次")


print("\n③ V2SubmitError")
e1 = video_v2.V2SubmitError("x")
check("默认 no_retry=True", getattr(e1, "no_retry", False) is True)
check("默认 delivered=False（可回退）", e1.delivered is False)
check("可显式 delivered=True", video_v2.V2SubmitError("x", delivered=True).delivered is True)


print("\n④⑤ upstream.call 的重试策略")
_orig = upstream.httpx.AsyncClient


class _FakeResp:
    status_code = 503
    headers = {}
    text = "upstream boom"

    def json(self):
        return {"error": "boom"}


class _FakeClient:
    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def request(self, *a, **kw):
        calls["n"] += 1
        return _FakeResp()


upstream.httpx.AsyncClient = _FakeClient
try:
    calls["n"] = 0
    st, payload, _ = asyncio.run(upstream.call(
        "https://fake/x", cfg={"max_retry": 3, "base_delay": 0, "max_delay": 0},
        json={}, idempotent=False))
    check("幂等键=False 遇 503 **只发 1 次**", calls["n"] == 1, f"实际 {calls['n']} 次")
    check("仍然把 503 交回调用方", st == 503)

    calls["n"] = 0
    st2, _, _ = asyncio.run(upstream.call(
        "https://fake/x", cfg={"max_retry": 2, "base_delay": 0, "max_delay": 0},
        json={}, idempotent=True))
    check("幂等键=True 遇 503 仍重试（共 3 次）", calls["n"] == 3, f"实际 {calls['n']} 次")
finally:
    upstream.httpx.AsyncClient = _orig

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
