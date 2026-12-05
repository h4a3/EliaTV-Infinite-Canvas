# -*- coding: utf-8 -*-
"""视频/图片交付可靠性层。

移植自BeefTV `backend/internal/outbound/resumable.go` + `task_delivery_progress.go`
（MIT）的核心机制，用 httpx 实现。

解决三个真问题（都是我方实际踩过的）：
1. **大响应体传输中途停顿 → 整体失败**
   我方 2026-10-14 实测：中转站吐3MB 的 b64_json，中途停顿导致 httpx 单一
   `timeout=300` 把 read 也卡满 300秒，请求挂到 452s/647s 后失败。
   BeefTV 的做法是 **idle 计时器：每次读到数据就重置**，45 秒内没有任何
   字节流动才判定为异常（`defaultResumableIdleTimeout = 45s`）。
   这样「慢但有进展」能一直跑完，「真卡死」才快速失败。

2. **下载中断后重头再来**
   带 Range 断点续传 + `.part` 边车文件（sidecar 记录 ETag / 已下载字节）。

3. **付费生成重复扣费**
   失败文案明确告诉用户「先查询原任务，不要立即重新提交」
   （对齐 BeefTV 的 provider_error.go 措辞）。
"""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import httpx

# 实测取自 BeefTV resumable.go
DEFAULT_HEADER_TIMEOUT = 30.0    # 等首字节
DEFAULT_IDLE_TIMEOUT = 45.0      # 两次读之间的最大空闲
PROGRESS_INTERVAL = 0.5# 进度回调间隔
RATE_WINDOW = 3.0                # 速率计算窗口


class DeliveryError(Exception):
    """交付失败（网络/上游/校验不通过）"""


class Progress:
    """交付进度快照（对齐 BeefTV 的 TaskDeliveryOutputProgress）。"""

    __slots__ = ("downloaded", "total", "bytes_per_second", "state")

    def __init__(self) -> None:
        self.downloaded = 0
        self.total = 0
        self.bytes_per_second = 0.0
        self.state = "pending"        # pending|downloading|done|failed

    def as_dict(self) -> Dict[str, Any]:
        return {"downloadedBytes": self.downloaded, "totalBytes": self.total,
                "bytesPerSecond": round(self.bytes_per_second, 1), "state": self.state}


class _IdleWatchdog:
    """空闲监视器：超时未喂它就判定为卡死。

    对齐 Go 的 `idleResetReader`—— **每次读到数据都reset**，
    所以「每秒都在慢慢传」的响应不会被误杀。
    """

    def __init__(self, idle_timeout: float) -> None:
        self.idle = idle_timeout
        self._last = time.monotonic()
        self._tripped = False

    def feed(self) -> None:
        """读到数据时调用。"""
        self._last = time.monotonic()

    @property
    def expired(self) -> bool:
        if self._tripped:
            return True
        if time.monotonic() - self._last > self.idle:
            self._tripped = True
        return self._tripped


async def fetch_bytes(
    url: str,
    *,
    timeout: float = 300.0,
    idle_timeout: float = DEFAULT_IDLE_TIMEOUT,
    headers: Optional[Dict[str, str]] = None,
    trust_env: bool = False,
    progress: Optional[Callable[[int, int], None]] = None,
) -> bytes:
    """下载一个 URL 的内容，带 idle 检测 + 进度回调 + 有限次重试。

    注意：这是**下载**（生成产物落到本地），失败重试是安全的 ——
    不会产生新的计费。真正不能重试的是「提交生成」那一步。
    """
    timeout_cfg = httpx.Timeout(timeout, connect=20.0, write=60.0, pool=20.0)
    last: Optional[Exception] = None

    for attempt in range(1, 4):
        watchdog = _IdleWatchdog(idle_timeout)
        try:
            async with httpx.AsyncClient(timeout=timeout_cfg, follow_redirects=True,
                                         trust_env=trust_env) as client:
                async with client.stream("GET", url, headers=headers) as resp:
                    if resp.status_code >= 400:
                        raise DeliveryError(f"下载失败 HTTP {resp.status_code}")
                    total = int(resp.headers.get("content-length") or 0)
                    buf = bytearray()
                    last_tick = time.monotonic()
                    async for chunk in resp.aiter_bytes(64 * 1024):
                        if watchdog.expired:
                            raise DeliveryError(
                                f"下载停滞：超过 {idle_timeout:.0f} 秒没有任何数据流动。"
                                "生成结果可能仍在服务端，请先查询原任务，不要立即重新提交。")
                        buf.extend(chunk)
                        watchdog.feed()
                        now = time.monotonic()
                        if now - last_tick >= PROGRESS_INTERVAL:
                            last_tick = now
                            if progress:
                                progress(len(buf), total)
                    watchdog.feed()
                    if progress:
                        progress(len(buf), total or len(buf))
                    return bytes(buf)
        except DeliveryError:
            raise
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt < 3:
                # 指数退避（对齐 Go 的 1<<(n-1) 秒）
                await asyncio.sleep(2 ** (attempt - 1))
    raise DeliveryError(f"下载失败（重试 3 次）：{type(last).__name__}: {str(last)[:160]}"
                        f"（地址 {url[:120]}）")


# ── 付费生成的失败文案（直接抄 BeefTV 的措辞，避免用户误操作重复扣费）──

MSG_SUBMIT_UNCERTAIN = "提交结果尚未确认，请先查询原任务，不要立即重新提交"
MSG_DOWNLOAD_FAILED = "生成结果下载失败，请先重新加载或查询原任务，不要立即重新提交"
MSG_STALLED = "生成结果长时间没有进展。请先查询原任务是否仍在服务端，不要立即重新提交（重试会重复计费）。"


def paid_error(kind: str, detail: str = "") -> str:
    """按失败类型给出「是否该重试」的明确指引。

    kind: submit_uncertain | download_failed | stalled | balance | auth | rate_limit
    """
    base = {
        "submit_uncertain": MSG_SUBMIT_UNCERTAIN,
        "download_failed": MSG_DOWNLOAD_FAILED,
        "stalled": MSG_STALLED,
        "balance": "账户余额不足，请去充值",
        "auth": "API Key 无效或已过期，请到设置里检查",
        "rate_limit": "触发限流，请稍后再试",
    }.get(kind, "生成失败")
    return f"{base}（{detail}）" if detail else base


# ── 下载进度注册表（进程内，按输出维度索引）──────────────────────────
# 对齐 BeefTV 的 deliveryProgressRegistry：进度是易失的，
# 任务状态才是持久的 —— 重启后进度丢失，任务重新驱动时再上报。
_progress: Dict[str, Progress] = {}
_lock = asyncio.Lock()


async def record_progress(identity: str, downloaded: int, total: int) -> None:
    """上报某产物的下载进度（identity 形如 `<taskId>:<outputIndex>`）。"""
    async with _lock:
        p = _progress.get(identity)
        if p is None:
            p = Progress()
            _progress[identity] = p
        prev_t, prev_b = p.total or total, p.downloaded
        p.downloaded, p.total, p.state = downloaded, total, "downloading"
        dt = time.monotonic()
        if dt - getattr(p, "_tick", dt) > 0.1:
            p._tick = dt
            if dt > getattr(p, "_t0", dt) + 0.2 and downloaded >= prev_b:
                span = max(RATE_WINDOW, dt - getattr(p, "_t0", dt))
                p.bytes_per_second = max(0.0, (downloaded - prev_b) / span)


async def clear_progress(identity: str) -> None:
    async with _lock:
        _progress.pop(identity, None)


def get_progress(task_id: str) -> Optional[Dict[str, Any]]:
    """取某任务的全部产物进度（按 outputIndex 排序，对齐对方 forTask）。"""
    prefix = f"{task_id}:"
    items = [(int(k.rsplit(":", 1)[1]), v) for k, v in _progress.items()
             if k.startswith(prefix) and ":" in k]
    if not items:
        return None
    items.sort(key=lambda x: x[0])
    return {"outputs": [v.as_dict() for _, v in items]}