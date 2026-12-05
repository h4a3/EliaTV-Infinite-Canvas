# -*- coding: utf-8 -*-
"""Diagnose v2 submit common invalid param on acc04 with a short no-ref prompt."""
import asyncio
import sys
from pathlib import Path

HUB_ROOT = Path(r"E:\doudoudoubao")
sys.path.insert(0, str(HUB_ROOT))
sys.path.insert(0, str(HUB_ROOT / "doubao2api"))

from doubao2api.client import DoubaoChatClient  # noqa: E402
from hub.video_v2 import submit_v2, refresh_doubao_version  # noqa: E402


async def main():
    session_file = HUB_ROOT / "accounts" / "acc04" / ".doubao_session.json"
    client = DoubaoChatClient.from_session(session_file=str(session_file), timeout_seconds=60)
    async with client:
        version = await refresh_doubao_version(client, lambda l, t: print(l, t, flush=True))
        print("version:", version, flush=True)
        try:
            conv, raw = await submit_v2(
                client,
                prompt="一只橘猫坐在窗台上看雨，镜头缓慢推进，温暖治愈",
                ratio="16:9",
                duration=5,
                model="seedance_v2.0",
                images=[],
                trace_log=lambda level, text: print(level, text, flush=True),
            )
            print("OK conversation_id:", conv, flush=True)
        except Exception as exc:
            print("SUBMIT_ERROR:", repr(exc), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
