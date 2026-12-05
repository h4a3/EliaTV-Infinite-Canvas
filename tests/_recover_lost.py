# -*- coding: utf-8 -*-
"""Recover the lost acc02 video after confirmation, update task and node."""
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
from hub.video_v2 import _pull_chain, fetch_aispace_original, parse_creation_result, scan_creation_statuses  # noqa: E402

ACCOUNT = "acc02"
CONVERSATION_ID = "38440218497344514"
TASK_ID = "6dd25b6bff38"
NODE_ID = "nmtn6mhfb9zl"
POLL_SEC = 10
TIMEOUT_SEC = 20 * 60


def db_update(fid: str, size: int, name: str) -> None:
    import sqlite3
    db = sqlite3.connect(str(APP_ROOT / "data" / "workbench.db"))
    ts = time.strftime("%Y-%m-%dT%H:%M:%S")
    db.execute(
        "INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
        (fid, name, "video/mp4", "video", size, str(APP_ROOT / "data" / "files" / f"{fid}.mp4"), ts),
    )
    db.execute(
        "UPDATE tasks SET status='done', file_id=?, result=?, error=NULL, updated_at=? WHERE id=?",
        (fid, json.dumps({"video_name": name, "recovered": True, "account_id": ACCOUNT,
                          "conversation_id": CONVERSATION_ID}, ensure_ascii=False), ts, TASK_ID),
    )
    db.execute(
        "UPDATE nodes SET file_id=?, meta=?, updated_at=? WHERE id=? AND canvas_id=?",
        (fid, json.dumps({"recovered": True}, ensure_ascii=False), ts, NODE_ID, "7936d606742c"),
    )
    db.commit()
    db.close()


async def main() -> None:
    session_file = HUB_ROOT / "accounts" / ACCOUNT / ".doubao_session.json"
    client = DoubaoChatClient.from_session(session_file=str(session_file), timeout_seconds=120)
    deadline = time.monotonic() + TIMEOUT_SEC
    async with client:
        while time.monotonic() < deadline:
            try:
                data = await _pull_chain(client, CONVERSATION_ID)
            except Exception as exc:
                print(f"[poll] chain error: {exc}", flush=True)
                await asyncio.sleep(POLL_SEC)
                continue
            statuses = scan_creation_statuses(data)
            if statuses:
                print(f"[poll] statuses={statuses}", flush=True)
            found = parse_creation_result(data)
            if found:
                print("FOUND", json.dumps(found, ensure_ascii=False), flush=True)
                break
            await asyncio.sleep(POLL_SEC)
        else:
            print("TIMEOUT", flush=True)
            return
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
    name = f"recovered_lost_{CONVERSATION_ID}.mp4"
    db_update(fid, size, name)
    print("DONE", fid, size, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
