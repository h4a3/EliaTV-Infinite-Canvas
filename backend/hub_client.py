# -*- coding: utf-8 -*-
"""豆包 hub 的客户端。

合并后有两种模式，对调用方完全透明：

1. **进程内直连（默认，合并模式）**
   画布启动时把 hub 的 FastAPI app 挂进来并注册到本模块，之后所有请求用
   httpx 的 ASGITransport 直接打给 hub app —— 不走网络、不占端口。
   于是对外只剩 8100 一个端口，hub 不再是独立进程，也就没有「掉一个用不了」。

2. **HTTP 回退（独立进程模式，仅当挂载失败）**
   此时 hub 由 `hub_manager` 用子进程拉起，端口取环境变量 `DOUBAO_HUB_PORT`
   （默认 8000，**故意与主服务 8100 区分开**，否则子进程会和主服务抢端口）。
   ⚠️ 正常使用永远走模式 1，不会碰到这个端口。
"""
from __future__ import annotations

from typing import Any, Optional

import httpx

from .db import get_setting

DEFAULT_BASE = "http://127.0.0.1:8100/hub"

# 挂载成功后由 backend.app 注入
_hub_app: Optional[Any] = None


def register_hub_app(app: Any) -> None:
    """注册进程内的 hub 应用（挂载成功后调用）。"""
    global _hub_app
    _hub_app = app


def hub_inproc() -> bool:
    """当前是否走进程内直连。"""
    return _hub_app is not None


def hub_base() -> str:
    """hub 的 HTTP 基址。

    ⚠️⚠️ 用户 2026-10-21：「检查还有没有连接 8000 端口的，全部改成 8100」。
       合并后 hub 已经挂在本服务的 `/hub` 前缀下（`app.mount("/hub", hub_app)`），
       8000 上**没有任何监听**。但数据库里可能还存着老值
       `{"base_url": "http://127.0.0.1:8000"}`（设置面板以前写的），
       于是任何走 HTTP 的路径（SSE 转发、调试脚本）都会连到死端口 → 10061。
       ✅ 这里把「老值」自动迁移到 8100/hub，不用用户手动改设置、也不用改库。
    """
    cfg = get_setting("hub", {}) or {}
    base = (cfg.get("base_url") or DEFAULT_BASE).rstrip("/")
    # 老的独立进程地址（:8000 且没有 /hub 前缀）→ 迁到合并后的 8100
    if base in ("http://127.0.0.1:8000", "http://localhost:8000", "http://127.0.0.1:8000/"):
        return DEFAULT_BASE
    return base


class HubUnavailable(Exception):
    """hub 未启动或不可达。"""


async def hub_request(method: str, path: str, *, timeout: float = 30, **kwargs) -> httpx.Response:
    if _hub_app is not None:
        # 进程内直连：ASGITransport 把请求直接交给 hub 的 app，无网络开销
        try:
            transport = httpx.ASGITransport(app=_hub_app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://hub-inproc", timeout=timeout
            ) as client:
                return await client.request(method, path, **kwargs)
        except Exception as exc:  # noqa: BLE001
            raise HubUnavailable(f"豆包 hub 内部调用失败：{exc}") from exc

    # 回退：独立进程
    try:
        async with httpx.AsyncClient(base_url=hub_base(), timeout=timeout) as client:
            return await client.request(method, path, **kwargs)
    except httpx.HTTPError as exc:
        raise HubUnavailable(
            f"豆包 hub 不可达（{hub_base()}）：请先运行 E:\\doudoudoubao\\start-hub.bat"
        ) from exc
