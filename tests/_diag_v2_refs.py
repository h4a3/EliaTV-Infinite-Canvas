# -*- coding: utf-8 -*-
"""Diagnose v2 submit with 3 reference images and short prompt."""
import asyncio
import json
import sqlite3
import sys
from pathlib import Path

HUB_ROOT = Path(r"E:\doudoudoubao")
APP_ROOT = Path(r"E:\EliaTV-Infinite-Canvas")
sys.path.insert(0, str(HUB_ROOT))
sys.path.insert(0, str(HUB_ROOT / "doubao2api"))

from doubao2api.client import DoubaoChatClient  # noqa: E402
from hub.video_v2 import submit_v2, refresh_doubao_version  # noqa: E402

FILE_IDS = ["7e84363f9b42", "6bcb8831eaad", "c4110a60f626"]


async def main():
    db = sqlite3.connect(str(APP_ROOT / "data" / "workbench.db"))
    db.row_factory = sqlite3.Row
    rows = [dict(db.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()) for fid in FILE_IDS]
    db.close()
    session_file = HUB_ROOT / "accounts" / "acc04" / ".doubao_session.json"
    client = DoubaoChatClient.from_session(session_file=str(session_file), timeout_seconds=120)
    async with client:
        images = []
        for row in rows:
            att = await client.upload_image(Path(row["path"]).read_bytes(), row["name"] or "ref.png")
            uri = att.get("uri", "")
            print("uploaded", row["name"], uri[:50], flush=True)
            images.append({
                "uri": uri,
                "name": row["name"] or "ref.png",
                "cdn_url": att.get("cdn_url", ""),
                "width": att.get("width"),
                "height": att.get("height"),
            })
        try:
            conv, raw = await submit_v2(
                client,
                prompt="用这三张参考图生成一段5秒视频，保持人物特征一致，电影感",
                ratio="16:9",
                duration=5,
                model="seedance_v2.0",
                images=images,
                trace_log=lambda level, text: print(level, text, flush=True),
            )
            print("OK conversation_id:", conv, flush=True)
        except Exception as exc:
            print("SUBMIT_ERROR:", repr(exc), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
