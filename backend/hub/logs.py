# -*- coding: utf-8 -*-
"""实时日志中枢：内存环形缓冲 + SSE 广播。

所有后台工作（扫码登录、生成流水线）都往这里写日志，
前端通过 /api/events 的 SSE 长连接实时收到，
"正在做什么、卡在哪一步"一目了然。
"""
from __future__ import annotations

import asyncio
import functools
import json
from collections import deque
from datetime import datetime
from typing import AsyncIterator, Deque, List, Optional

MAX_HISTORY = 2000

_LEVEL_ICON = {"info": "·", "ok": "✓", "warn": "⚠", "error": "✗", "step": "▶"}


def _safe_console(text: str) -> None:
    """控制台打印永不抛异常。

    服务若从工作台/终端以“管道被关闭”的方式启动，print(flush=True)
    会抛 OSError，并让记录日志的接口全部 500。这里吞掉一切打印异常。
    """
    try:
        print(text, flush=True)
    except Exception:
        pass


class LogHub:
    """线程安全（借用 asyncio 环）的全局日志中心。"""

    def __init__(self) -> None:
        self._history: Deque[dict] = deque(maxlen=MAX_HISTORY)
        self._subscribers: List[asyncio.Queue] = []
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._seq = 0
        # 进程内旁路：主服务（FastAPI 8100）把 hub 合并进来后，
        # 用回调直接把日志灌进统一日志总线，不必再走 HTTP/SSE。
        self._sinks: List = []

    def add_sink(self, fn) -> None:
        """注册一个「每条日志都会被调用一次」的回调（进程内桥接用）。

        ⚠️⚠️ 为什么需要它（用户 2026-10-21「实时日志根本没有返回豆包发送的参数」）：
          合并模式下前端唯一的日志来源是 `backend/log_bus.hub_log_forwarder()`，
          而那个函数用 httpx 去连 `http://127.0.0.1:8000/api/events` ——
          可 hub 已经**不是独立进程**了，8000 上什么都没有。
          结果：豆包侧日志（发给豆包的参数、参数确认清单、限流原因…）
          **一条都没到前端**，用户看到的是空日志面板 + 没有「核对参数并提交」按钮。
          ✅ 这里加一个纯内存旁路，彻底绕开网络。
        """
        if fn not in self._sinks:
            self._sinks.append(fn)

    # -- 发布 ------------------------------------------------------------

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """记下主事件循环，供后台线程日志转投。"""
        self._loop = loop

    def log(
        self,
        message: str,
        level: str = "info",
        task_id: str = "",
        account_id: str = "",
        # ⚠️ 画布归属（用户 2026-10-23：视频日志没有任何输出）——
        #   带上它，写库时就不用再靠 provider_task_id 反查（会慢一拍导致丢日志）。
        canvas_id: str = "",
    ) -> dict:
        entry = {
            "seq": self._next_seq(),
            "ts": datetime.now().strftime("%H:%M:%S"),
            "level": level,
            "task_id": task_id,
            "account_id": account_id,
            "canvas_id": canvas_id,
            "message": message,
        }
        self._history.append(entry)
        self._broadcast(entry)
        icon = _LEVEL_ICON.get(level, "·")
        prefix = "".join(
            p for p in (f"[{entry['ts']}]",
                        f"[{task_id}]" if task_id else "",
                        f"[{account_id}]" if account_id else "")
            if p
        )
        _safe_console(f"{prefix} {icon} {message}")
        return entry

    # 便捷别名
    def step(self, msg: str, **kw) -> dict:
        return self.log(msg, level="step", **kw)

    def ok(self, msg: str, **kw) -> dict:
        return self.log(msg, level="ok", **kw)

    def warn(self, msg: str, **kw) -> dict:
        return self.log(msg, level="warn", **kw)

    def error(self, msg: str, **kw) -> dict:
        return self.log(msg, level="error", **kw)

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def _broadcast(self, entry: dict) -> None:
        for q in list(self._subscribers):
            try:
                q.put_nowait(entry)
            except asyncio.QueueFull:
                pass
        # 进程内旁路（主服务的统一日志总线）
        for fn in list(self._sinks):
            try:
                fn(entry)
            except Exception:  # noqa: BLE001
                pass   # 日志桥接出错绝不能影响生成流水线

    # 后台线程（如 QRLogin 线程）调用时转投到主循环
    def log_threadsafe(self, message: str, level: str = "info", **kw) -> None:
        if self._loop is None or self._loop is _running_loop():
            self.log(message, level=level, **kw)
            return
        self._loop.call_soon_threadsafe(
            functools.partial(self.log, message, level=level, **kw)
        )

    # -- 订阅 ------------------------------------------------------------

    def history(self, limit: int = 300) -> List[dict]:
        entries = list(self._history)
        return entries[-limit:]

    async def subscribe(self) -> AsyncIterator[dict]:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subscribers.append(q)
        try:
            while True:
                entry = await q.get()
                yield entry
        finally:
            self._subscribers.remove(q)


def _running_loop() -> Optional[asyncio.AbstractEventLoop]:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


log_hub = LogHub()


def sse_format(entry: dict) -> str:
    return f"data: {json.dumps(entry, ensure_ascii=False)}\n\n"
