# -*- coding: utf-8 -*-
"""把 `files.path` 里指向**旧目录**的绝对路径改成当前仓库的路径。

背景（2026-10-25）：项目从 `E:\\Infinite-canvas` 改名为 `E:\\EliaTV-Infinite-Canvas`，
`files` 表里 587 行存的都是**绝对路径** → 仓库一改名，所有历史素材
（图片/视频/音频）全部 404，缩略图空白、视频播不了。

✅ 根治在读端：`backend/db.py` 的 `resolve_file_path()` 会在路径失效时
   按 `data/files/` 片段重定位到当前仓库（代码里已加）。
本脚本负责**把库里的历史脏数据一次性洗干净**（双保险 + 让 DB 自洽）。

用法：
    .venv/Scripts/python.exe tools/fix_file_paths.py          # 只报告
    .venv/Scripts/python.exe tools/fix_file_paths.py --apply  # 真改
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.db import DATA_DIR, DB_PATH, FILES_DIR, PROFILES_DIR, resolve_file_path  # noqa: E402
from backend.routers.settings_api import _rebase  # noqa: E402
import sqlite3  # noqa: E402

APPLY = "--apply" in sys.argv


def main():
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT id, path FROM files").fetchall()
    fixed = missing = 0
    samples = []
    for r in rows:
        old = r["path"]
        new = str(resolve_file_path(old))
        if new == old:
            continue
        if not os.path.exists(new):
            missing += 1
            if len(samples) < 5:
                samples.append((r["id"], old, "文件本体也不在当前仓库"))
            continue
        fixed += 1
        if len(samples) < 5:
            samples.append((r["id"], old, new))
        if APPLY:
            con.execute("UPDATE files SET path=? WHERE id=?", (new, r["id"]))
    if APPLY:
        con.commit()
    con.close()

    print(f"files 总数 {len(rows)}")
    print(f"  路径可重定位 : {fixed}")
    print(f"  重定位后仍不存在: {missing}")
    print(f"  模式: {'已写入' if APPLY else '试运行（加 --apply 生效）'}")
    for sid, old, new in samples:
        print(f"   - {sid}\n       旧: {old}\n       新: {new}")
    if not APPLY and fixed:
        print("\n提示：加 --apply 执行修复")


def fix_settings():
    """把 settings 表里 `deepseek.skills[].path` / `skill_path` 的旧绝对路径也重定位。

    ⚠️ `files.path` 只是其中一种；**任何存进 DB 的绝对路径**在仓库搬家后都会失效。
    这里顺手把 Skill 路径也清掉（后端读的时候另有 `_rebase` 兜底）。
    """
    import json as _json
    from backend.db import get_setting, set_setting
    cfg = get_setting("deepseek", {}) or {}
    if not isinstance(cfg, dict):
        return 0
    n = 0
    if isinstance(cfg.get("skill_path"), str):
        new = _rebase(cfg["skill_path"])
        if new != cfg["skill_path"]:
            cfg["skill_path"] = new
            n += 1
    if isinstance(cfg.get("skills"), list):
        for sk in cfg["skills"]:
            if isinstance(sk, dict) and isinstance(sk.get("path"), str):
                new = _rebase(sk["path"])
                if new != sk["path"]:
                    sk["path"] = new
                    n += 1
    if n:
        set_setting("deepseek", cfg)
    return n


if __name__ == "__main__":
    main()
    print("\n--- settings.deepseek 里的 Skill 路径 ---")
    if "--apply" in sys.argv:
        from backend.db import init
        init()
        k = fix_settings()
        print(f"已修正 {k} 处 Skill 路径")
    else:
        print("试运行（加 --apply 生效）")
