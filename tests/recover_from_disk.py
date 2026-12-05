# -*- coding: utf-8 -*-
"""按**磁盘上的产物文件**补回丢失的视频（用户 2026-10-18：hub 重启后节点内容丢失）。

⚠️ 为什么不用 `fix_lost_videos.py`：那个脚本靠**向 hub 查任务**，而 hub 重启后
内存任务全清空 → 一条都查不到（实测「补齐 0 条」）。
但**成片文件还在磁盘上**（hub 的产物目录 + data/files），
所以这里改成**按文件名去磁盘上找**：

    本地任务 result.hub_video_file / result.video_name
      → 在 hub 产物目录里找同名 mp4
      → 复制进 data/files、INSERT files、UPDATE tasks.file_id

用法：
    .venv/Scripts/python.exe tests/recover_from_disk.py            # 先看会补哪些
    .venv/Scripts/python.exe tests/recover_from_disk.py --apply    # 真执行
"""
import json
import shutil
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import db  # noqa: E402
from backend.db import execute, query  # noqa: E402

db.init()   # ⚠️ 必须先 init，否则 query() 直接断言失败
from backend.task_poller import hub_output_path  # noqa: E402

APPLY = "--apply" in sys.argv


def main() -> int:
    # ① 收集所有缺失 file_id 的视频任务
    rows = query(
        "SELECT id, result, status FROM tasks "
        "WHERE provider='doubao' AND status IN ('failed','done')"
    )
    pending = []
    for r in rows:
        try:
            res = json.loads(r["result"] or "{}")
        except (TypeError, ValueError):
            res = {}
        if r["status"] == "done" and res.get("file_id"):
            continue          # 正常
        name = res.get("hub_video_file") or res.get("video_name")
        if name:
            pending.append((r["id"], name, r["status"], res))

    print(f"待检查的缺失任务：{len(pending)} 条")
    hits, misses = [], []
    for tid, name, status, res in pending:
        src = hub_output_path(Path(name).name)
        if src and Path(src).is_file():
            hits.append((tid, name, status, res, src))
        else:
            misses.append((tid, name))

    print(f"磁盘上能找到成片的：{len(hits)} 条")
    for tid, name, status, res, src in hits:
        print(f"  ✓ {tid}  {Path(name).name}  ({Path(src).stat().st_size // 1024} KB)")
    if misses:
        print(f"磁盘上找不到（成片确实丢了）：{len(misses)} 条")
        for tid, name in misses[:8]:
            print(f"  ✗ {tid}  {Path(str(name)).name}")

    if not APPLY:
        print("\n（预览模式，加 --apply 执行）")
        return 0

    fixed = 0
    for tid, name, status, res, src in hits:
        try:
            data = Path(src).read_bytes()
            fid = uuid.uuid4().hex[:12]
            vp = Path(f"data/files/{fid}.mp4")
            vp.parent.mkdir(parents=True, exist_ok=True)
            vp.write_bytes(data)
            execute(
                "INSERT OR IGNORE INTO files(id,name,mime,kind,size,path,created_at)"
                " VALUES(?,?,?,?,?,?,datetime('now','localtime'))",
                (fid, Path(name).name, "video/mp4", "video", len(data), str(vp)),
            )
            res["file_id"] = fid
            res["recovered_from"] = str(src)
            res.pop("hub_video_file", None)
            execute(
                "UPDATE tasks SET status='done', file_id=?, result=?, error=NULL,"
                " updated_at=datetime('now','localtime') WHERE id=?",
                (fid, json.dumps(res, ensure_ascii=False), tid),
            )
            print(f"  → 已补回 {tid} → {fid}")
            fixed += 1
        except Exception as exc:  # noqa: BLE001
            print(f"  ✗ {tid} 补回失败：{exc}")
    print(f"\n共补回 {fixed} 条")
    return 0


if __name__ == "__main__":
    sys.exit(main())
