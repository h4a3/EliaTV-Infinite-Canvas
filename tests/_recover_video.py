# -*- coding: utf-8 -*-
"""One-off recovery: wait for accepted Doubao video, download to Infinite-canvas, update task."""
import asyncio
import json
import sys
import time
from pathlib import Path

HUB_ROOT = Path(r"E:\doudoudoubao")
APP_ROOT = Path(r"E:\EliaTV-Infinite-Canvas")
sys.path.insert(0, str(HUB_ROOT))
sys.path.insert(0, str(HUB_ROOT / "doubao2api"))

from doubao2api.client import DoubaoChatClient  # noqa: E402
from hub.nomark import download_video  # noqa: E402
from hub.video_v2 import (  # noqa: E402
    _pull_chain,
    fetch_aispace_original,
    parse_creation_result,
    scan_creation_statuses,
)

ACCOUNT = "acc04"
CONVERSATION_ID = "38439733474182402"
TASK_ID = "667466694d9a"
POLL_SEC = 10
TIMEOUT_SEC = 15 * 60


def db_insert_file(fid: str, name: str, mime: str, kind: str, size: int, path: str) -> None:
    import sqlite3
    db = sqlite3.connect(str(APP_ROOT / "data" / "workbench.db"))
    cur = db.cursor()
    cur.execute(
        "INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
        (fid, name, mime, kind, size, path, time.strftime("%Y-%m-%dT%H:%M:%S")),
    )
    db.commit()
    db.close()


def db_mark_task_done(task_id: str, file_id: str, result: dict) -> None:
    import sqlite3
    db = sqlite3.connect(str(APP_ROOT / "data" / "workbench.db"))
    cur = db.cursor()
    cur.execute(
        "UPDATE tasks SET status='done', file_id=?, result=?, error=NULL, updated_at=? WHERE id=?",
        (file_id, json.dumps(result, ensure_ascii=False), time.strftime("%Y-%m-%dT%H:%M:%S"), task_id),
    )
    db.commit()
    db.close()


async def main() -> None:
    session_file = HUB_ROOT / "accounts" / ACCOUNT / ".doubao_session.json"
    client = DoubaoChatClient.from_session(session_file=str(session_file), timeout_seconds=120)
    deadline = time.monotonic() + TIMEOUT_SEC
    found = None
    async with client:
        while time.monotonic() < deadline:
            try:
                data = await _pull_chain(client, CONVERSATION_ID)
            except Exception as exc:
                print(f"[poll] chain error: {exc}", flush=True)
                await asyncio.sleep(POLL_SEC)
                continue
            statuses = scan_creation_statuses(data)
            print(f"[poll] statuses={statuses}", flush=True)
            found = parse_creation_result(data)
            if found:
                print("FOUND:", json.dumps(found, ensure_ascii=False, indent=2), flush=True)
                break
            await asyncio.sleep(POLL_SEC)
    if not found:
        print("TIMEOUT: no video found", flush=True)
        return

    video_url = found.get("video_url", "")
    vid = found.get("vid", "")
    clean_url = ""
    if vid:
        try:
            clean_url = await fetch_aispace_original(client, vid)
        except Exception as exc:
            print("aispace error:", exc, flush=True)
    final_url = clean_url or video_url
    if not final_url:
        print("NO URL", flush=True)
        return

    # Save to Infinite-canvas data/files with a fresh id
    import uuid
    fid = uuid.uuid4().hex[:12]
    dest = APP_ROOT / "data" / "files" / f"{fid}.mp4"
    try:
        size = await download_video(final_url, dest)
    except Exception as exc:
        print("download error:", exc, flush=True)
        return
    print(f"downloaded {size} bytes -> {dest}", flush=True)
    name = f"recovered_{CONVERSATION_ID}.mp4"
    db_insert_file(fid, name, "video/mp4", "video", size, str(dest))
    db_mark_task_done(TASK_ID, fid, {
        "video_name": name,
        "recovered": True,
        "account_id": ACCOUNT,
        "conversation_id": CONVERSATION_ID,
        "vid": vid,
    })
    print(f"DB updated task {TASK_ID} file {fid}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
