# -*- coding: utf-8 -*-
"""Download already-generated Doubao video and update failed task."""
import asyncio
import json
import sys
import time
import uuid
from pathlib import Path

HUB_ROOT = Path(r"E:\doudoudoubao")
APP_ROOT = Path(r"E:\EliaTV-Infinite-Canvas")
sys.path.insert(0, str(HUB_ROOT))
sys.path.insert(0, str(HUB_ROOT / "doubao2api"))

from doubao2api.client import DoubaoChatClient  # noqa: E402
from hub.nomark import download_video, fetch_original_url_by_vid  # noqa: E402
from hub.video_v2 import _pull_chain, fetch_aispace_original, parse_creation_result  # noqa: E402

ACCOUNT = "acc04"
CONVERSATION_ID = "38440064068283394"
TASK_ID = "7f04aef32729"


def db_insert_file(fid: str, name: str, mime: str, kind: str, size: int, path: str) -> None:
    import sqlite3
    db = sqlite3.connect(str(APP_ROOT / "data" / "workbench.db"))
    db.execute(
        "INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
        (fid, name, mime, kind, size, path, time.strftime("%Y-%m-%dT%H:%M:%S")),
    )
    db.commit()
    db.close()


def db_mark_task_done(task_id: str, file_id: str, result: dict) -> None:
    import sqlite3
    db = sqlite3.connect(str(APP_ROOT / "data" / "workbench.db"))
    db.execute(
        "UPDATE tasks SET status='done', file_id=?, result=?, error=NULL, updated_at=? WHERE id=?",
        (file_id, json.dumps(result, ensure_ascii=False), time.strftime("%Y-%m-%dT%H:%M:%S"), task_id),
    )
    db.commit()
    db.close()


async def main() -> None:
    session_file = HUB_ROOT / "accounts" / ACCOUNT / ".doubao_session.json"
    client = DoubaoChatClient.from_session(session_file=str(session_file), timeout_seconds=120)
    async with client:
        data = await _pull_chain(client, CONVERSATION_ID)
        found = parse_creation_result(data)
        if not found:
            print("no creation", flush=True)
            return
        print("found", json.dumps(found, ensure_ascii=False), flush=True)
        video_url = found.get("video_url", "")
        vid = found.get("vid", "")
        clean_url = ""
        if vid:
            try:
                clean_url = await fetch_aispace_original(client, vid)
            except Exception as exc:
                print("aispace err", exc, flush=True)
            if not clean_url:
                clean_url = await fetch_original_url_by_vid(vid) or ""
        final_url = clean_url or video_url
        if not final_url:
            print("NO URL", flush=True)
            return
        fid = uuid.uuid4().hex[:12]
        dest = APP_ROOT / "data" / "files" / f"{fid}.mp4"
        size = await download_video(final_url, dest)
        print("downloaded", size, dest, flush=True)
        name = f"recovered_{CONVERSATION_ID}.mp4"
        db_insert_file(fid, name, "video/mp4", "video", size, str(dest))
        db_mark_task_done(TASK_ID, fid, {
            "video_name": name,
            "recovered": True,
            "account_id": ACCOUNT,
            "conversation_id": CONVERSATION_ID,
            "vid": vid,
            "used_clean_url": bool(clean_url),
        })
        print("done", fid, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
