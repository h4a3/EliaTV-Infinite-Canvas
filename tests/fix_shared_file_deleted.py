# -*- coding: utf-8 -*-
"""修复：把「仍被存活节点引用、却已被标记删除」的文件恢复回来。

背景（用户 2026-10-23 报「AI 生成的图片节点数据被清除了」）：
  删节点时后端**无条件** `UPDATE files SET deleted_at=...`，没判断这个文件
  是否还被**别的节点**引用。而有些文件是天然共享的：
    · `preset-frame-start` / `preset-frame-end`（首帧/尾帧预置图，跨画布共享）
    · 同一张上传图被拖到多个节点
  删掉任意一个节点 → 文件被隐藏 → 其余引用它的节点**全部裂图**。

  后端逻辑已修（见 backend/routers/canvases.py 的 `_fids_used_by_others`），
  本脚本负责把**历史误删**的那批恢复回来。

用法：
  .venv/Scripts/python.exe tests/fix_shared_file_deleted.py           # 只体检
  .venv/Scripts/python.exe tests/fix_shared_file_deleted.py --apply   # 真恢复
"""
import sqlite3
import sys
from pathlib import Path

APPLY = "--apply" in sys.argv
DB = Path(__file__).resolve().parent.parent / "data" / "workbench.db"

conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row

rows = list(conn.execute("""
    SELECT f.id, f.name, f.kind, f.path, f.deleted_at, COUNT(n.id) AS refs
    FROM files f
    JOIN nodes n ON n.file_id = f.id AND n.deleted_at IS NULL
    WHERE f.deleted_at IS NOT NULL
    GROUP BY f.id
    ORDER BY refs DESC, f.id
"""))

print(f"库里: {DB}")
print(f"「已标记删除、但仍被存活节点引用」的文件：{len(rows)} 个\n")

if not rows:
    print("没有需要修复的，收工。")
    sys.exit(0)

total_refs = 0
for r in rows:
    total_refs += r["refs"]
    on_disk = Path(r["path"]).exists() if r["path"] else False
    print(f"  {r['id']:<22} refs={r['refs']:<3} {r['kind']:<6} "
          f"{str(r['name'])[:34]:<36} 磁盘在={on_disk}  del={r['deleted_at']}")

print(f"\n涉及 {total_refs} 个节点会因此恢复显示。")

if not APPLY:
    print("\n（只体检，未改动。加 --apply 才真正恢复）")
    sys.exit(0)

ids = [r["id"] for r in rows]
with conn:
    conn.executemany("UPDATE files SET deleted_at=NULL WHERE id=?", [(i,) for i in ids])

print(f"\n✓ 已恢复 {len(ids)} 个文件（deleted_at 置空）")

# 复查
left = conn.execute("""
    SELECT COUNT(*) FROM (
      SELECT f.id FROM files f
      JOIN nodes n ON n.file_id = f.id AND n.deleted_at IS NULL
      WHERE f.deleted_at IS NOT NULL GROUP BY f.id)
""").fetchone()[0]
print("复查：仍有「被引用但已删除」的文件", left, "个")
