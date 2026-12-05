# -*- coding: utf-8 -*-
"""豆包 hub 自动托管：AI 无限画布启动时自动拉起豆包工作流，无需手动开第二个窗口。"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import httpx

DOUBAO_ROOT = Path(r"E:\doudoudoubao")
HUB_PY = DOUBAO_ROOT / ".venv" / "Scripts" / "python.exe"
# ⚠️ 这是「hub 没能挂载」时**独立进程**用的端口，和主服务的 8100 必须区分开，
#   否则拉起子进程会和主服务抢同一个端口。合并模式下这段代码根本不会执行。
HUB_PORT = int(os.environ.get("DOUBAO_HUB_PORT", "8101"))
HUB_STATE_URL = f"http://127.0.0.1:{HUB_PORT}/api/state"

_hub_proc: asyncio.subprocess.Process | None = None


async def hub_alive() -> bool:
    """hub 是否在线。

    ⚠️ 2026-10-21 修：合并模式（hub 挂在本进程 8100/hub）下，
       **不能**再去问「独立进程端口」—— 那个端口早就没人监听了，
       于是 hub 一直显示「离线」（是我把降级端口从 8000 改成 8101 引入的）。
    ✅ 优先问**进程内**的 hub（hub_client 走 ASGI 直连，不占端口）；
       进程内没有时（真正的独立进程模式）再退回去问那个端口。
    """
    try:
        from . import hub_client
        r = await hub_client.hub_request("GET", "/api/state")
        if r.status_code == 200:
            return True
    except Exception:
        pass
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            resp = await client.get(HUB_STATE_URL)
            return resp.status_code == 200
    except Exception:
        return False


async def ensure_doubao_hub() -> None:
    """如果豆包 hub 未运行，则自动用子进程启动它。"""
    global _hub_proc
    if await hub_alive():
        return
    if not HUB_PY.exists():
        return
    try:
        _hub_proc = await asyncio.create_subprocess_exec(
            str(HUB_PY),
            "-m", "hub.server",
            cwd=str(DOUBAO_ROOT),
            env={**os.environ, "DOUBAO_HUB_PORT": str(HUB_PORT)},
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        # 等待端口就绪
        for _ in range(40):
            if await hub_alive():
                return
            await asyncio.sleep(0.5)
    except Exception:
        pass


async def hub_watchdog(interval: float = 20.0) -> None:
    """常驻看门狗：hub 掉线就自动拉回，用户只需管画布这一个进程。

    没有它的话 ensure_doubao_hub 只在画布启动时跑一次；hub 中途崩掉（比如
    豆包侧风控、浏览器进程被杀）之后画布就再也连不上了，得手动开窗口。
    """
    misses = 0
    while True:
        try:
            await asyncio.sleep(interval)
            if await hub_alive():
                misses = 0
                continue
            misses += 1
            # 连续两次探测失败才判定掉线，避免豆包侧瞬时卡顿造成误重启
            if misses >= 2:
                await ensure_doubao_hub()
                misses = 0
        except asyncio.CancelledError:
            return
        except Exception:
            # 看门狗自身出错不能让循环退出
            await asyncio.sleep(interval)
