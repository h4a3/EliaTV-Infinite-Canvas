# -*- coding: utf-8 -*-
"""按**豆包会话 id**找回丢失的视频（用户 2026-10-18）。

用户要求：「生成视频前就有对话名和对话 id，重启后也知道是哪个视频节点」。
→ 本脚本就是这条链路的执行端：
   本地 `tasks.result.conversation_id` → 用**同一账号**的客户端去豆包拉那个会话
   → 若已生成出视频（creation 块 status=3），直接存进本地并回填 `file_id`。

为什么需要它：
  · hub 的任务表在**内存**里，重启即失忆 → 轮询接不上了；
  · 但**豆包那边的会话和成片一直在** —— 凭会话 id 就能直接取回，
    **不用重新生成、不消耗额度**。
  · `tests/recover_from_disk.py` 只能救「已落过盘、只是 DB 没记」的；
    这个能救「豆包已生成、但本地什么都没留」的。

用法：
    .venv/Scripts/python.exe tests/recover_by_conversation.py           # 预览
    .venv/Scripts/python.exe tests/recover_by_conversation.py --apply   # 执行
"""
import asyncio
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import db  # noqa: E402
from backend.db import execute, query  # noqa: E402

db.init()
APPLY = "--apply" in sys.argv


async def probe_one(res: dict) -> tuple[str, str] | None:
    """按会话 id 去豆包查；返回 (vid, video_url) 或 None。"""
    conv = str(res.get("conversation_id") or "")
    acc = str(res.get("account_id") or "")
    if not conv or not acc:
        return None
    sys.path.insert(0, r"E:\doudoudoubao\doubao2api")
    from doubao2api.client import DoubaoChatClient  # noqa: PLC0415
    from backend.hub.config import session_file  # noqa: PLC0415
    from backend.hub.video_v2 import parse_creation_result, _pull_chain  # noqa: PLC0415

    sf = session_file(acc)
    if not sf.exists():
        return None
    client = DoubaoChatClient.from_session(session_file=str(sf), timeout_seconds=30)
    async with client:
        data = await _pull_chain(client, conv)
    got = parse_creation_result(data)
    if got:
        return str(got.get("vid") or ""), str(got.get("video_url") or "")
    return None


async def main() -> int:
    rows = query(
        "SELECT id, source_node_id, result, status FROM tasks "
        "WHERE provider='doubao' AND status IN ('failed','running','done')"
    )
    pending = []
    for r in rows:
        try:
            res = json.loads(r["result"] or "{}")
        except (TypeError, ValueError):
            continue
        if res.get("file_id"):
            continue
        if res.get("conversation_id"):
            pending.append((r, res))
    print(f"带会话 id 但未落库的任务：{len(pending)} 条")

    hits, still = [], []
    for r, res in pending:
        got = await probe_one(res)
        if got:
            hits.append((r, res, got))
            print(f"  ✓ {r['id']} (节点 {str(r.get('source_node_id'))[:10]}) "
                  f"豆包已出片 vid={got[0][:14]}")
        else:
            still.append((r, res))
    if still:
        print(f"豆包里还没出片（可能真在生成中）：{len(still)} 条")
        for r, res in still[:6]:
            print(f"  · {r['id']} 会话 {str(res.get('conversation_id'))[:22]}")
    if not APPLY:
        print("\n（预览模式，加 --apply 执行）")
        return 0

    import httpx  # noqa: PLC0415
    fixed = 0
    async with httpx.AsyncClient(trust_env=False, timeout=120) as h:
        for r, res, (_vid, url) in hits:
            try:
                resp = await h.get(url)
                data = resp.content
                fid = uuid.uuid4().hex[:12]
                vp = Path(f"data/files/{fid}.mp4")
                vp.parent.mkdir(parents=True, exist_ok=True)
                vp.write_bytes(data)
                execute(
                    "INSERT OR IGNORE INTO files(id,name,mime,kind,size,path,created_at)"
                    " VALUES(?,?,?,?,?,?,datetime('now','localtime'))",
                    (fid, f"conv_{r['id']}.mp4", "video/mp4", "video",
                     len(data), str(vp)),
                )
                res["file_id"] = fid
                res["recovered_by"] = "conversation_id"
                execute(
                    "UPDATE tasks SET status='done', file_id=?, result=?, error=NULL,"
                    " updated_at=datetime('now','localtime') WHERE id=?",
                    (fid, json.dumps(res, ensure_ascii=False), r["id"]),
                )
                print(f"  → 已找回 {r['id']} → {fid}")
                fixed += 1
            except Exception as exc:  # noqa: BLE001
                print(f"  ✗ {r['id']} 找回失败：{exc}")
    print(f"\n共找回 {fixed} 条")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
