# -*- coding: utf-8 -*-
"""Diagnose v2 submit with refs when attachment + text are in a single message."""
import asyncio
import json
import sqlite3
import sys
import time
import uuid
from pathlib import Path

HUB_ROOT = Path(r"E:\doudoudoubao")
APP_ROOT = Path(r"E:\EliaTV-Infinite-Canvas")
sys.path.insert(0, str(HUB_ROOT))
sys.path.insert(0, str(HUB_ROOT / "doubao2api"))

from doubao2api.client import DoubaoChatClient  # noqa: E402
from hub.video_v2 import (  # noqa: E402
    BOT_ID,
    _attachment_message,
    _base_option,
    _text_message,
    _v2_query_params,
)

FILE_IDS = ["7e84363f9b42", "6bcb8831eaad", "c4110a60f626"]


async def main():
    db = sqlite3.connect(str(APP_ROOT / "data" / "workbench.db"))
    db.row_factory = sqlite3.Row
    rows = [dict(db.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()) for fid in FILE_IDS]
    db.close()
    session_file = HUB_ROOT / "accounts" / "acc04" / ".doubao_session.json"
    client = DoubaoChatClient.from_session(session_file=str(session_file), timeout_seconds=60)
    async with client:
        images = []
        for row in rows:
            att = await client.upload_image(Path(row["path"]).read_bytes(), row["name"] or "ref.png")
            print("uploaded", att.get("uri"), flush=True)
            images.append({
                "uri": att.get("uri", ""),
                "name": row["name"] or "ref.png",
                "cdn_url": att.get("cdn_url", ""),
                "width": att.get("width"),
                "height": att.get("height"),
                "format": att.get("format", ""),
            })

        now_ms = int(time.time() * 1000)
        collect_id = str(uuid.uuid4())
        prompt = "用这三张参考图生成一段5秒视频，保持人物特征一致，电影感"
        ratio = "16:9"
        duration = 5
        model = "seedance_v2.0"
        att_msg = _attachment_message(images)
        txt_msg = _text_message(prompt, ratio)
        payload = {
            "client_meta": {
                "local_conversation_id": f"local_{uuid.uuid4().hex[:16]}",
                "conversation_id": "",
                "bot_id": BOT_ID,
                "last_section_id": "",
                "last_message_index": None,
            },
            "messages": [{
                "local_message_id": str(uuid.uuid4()),
                "content_block": att_msg["content_block"] + txt_msg["content_block"],
                "message_status": 0,
            }],
            "option": _base_option(now_ms, str(uuid.uuid4()), True, collect_id),
            "chat_ability": {
                "ability_type": 17,
                "ability_param": json.dumps(
                    {"ratio": ratio, "model": model, "duration": duration},
                    ensure_ascii=False, separators=(",", ":"),
                ),
            },
            "user_context": [],
            "ext": {
                "answer_with_suggest": "0",
                "fp": client.fp,
                "sub_conv_firstmet_type": "1",
                "collection_id": collect_id,
                "conversation_init_option": '{"need_ack_conversation":true}',
                "commerce_credit_config_enable": "0",
            },
        }

        from urllib.parse import urlencode
        url = f"{client.BASE_URL}/chat/completion?{urlencode(_v2_query_params(client))}"
        headers = {
            "Content-Type": "application/json",
            "Agw-Js-Conv": "str, str",
            "last-event-id": "undefined",
            "x-flow-trace": f"04-{uuid.uuid4().hex[:32]}-{uuid.uuid4().hex[:16]}-01",
        }
        async with client.session.post(
            url,
            data=json.dumps(payload, ensure_ascii=False),
            headers=headers,
            timeout=60,
        ) as resp:
            raw = await resp.text()
        print("HTTP", resp.status, flush=True)
        print(raw[:2000], flush=True)
        if "STREAM_ERROR" in raw:
            print("RESULT: STREAM_ERROR", flush=True)
        elif "SSE_ACK" in raw or "conversation_id" in raw:
            print("RESULT: likely ACK", flush=True)
        else:
            print("RESULT: unknown", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
