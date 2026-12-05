# -*- coding: utf-8 -*-
"""把「因为 ImportError 而没落盘」的视频补回到画布任务。

背景：`task_poller` 里有一句错误的 `from .hub_client import hub_output_path`，
视频在豆包那边**已经生成完成、文件也写进了 output/**，但轮询到 done 这一步抛
ImportError → 任务被标成 failed，用户看到「视频生成时 cannot import name …」，
片子在磁盘上却真实存在。

这个脚本做的事：对每条 failed 且 error 含 hub_output_path 的任务，
按 `provider_task_id` 在 hub output 目录里找到产物 → 存进 files 表 → 任务改回 done。
（代码本身已修，这里只补历史数据。）
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import db  # noqa: E402
from backend.db import FILES_DIR, execute, new_id, now, query  # noqa: E402

db.init()   # ⚠️ 必须先初始化，否则 query() 直接断言失败

# hub 的产物目录：PROJECT_ROOT/output。工程里 PROJECT_ROOT 优先取 doudoudoubao。
CANDIDATES = [pathlib.Path(r"E:\doudoudoubao\output"), ROOT / "output"]


def find_video(prov_task_id: str):
    for d in CANDIDATES:
        if not d.is_dir():
            continue
        hits = sorted(d.glob(f"*_{prov_task_id}_*.mp4"))
        if hits:
            return hits[-1]
    return None


def main():
    """扫描**所有**失败的豆包任务，只要 output 目录里有对应成片就补回。

    ⚠️ 不按 error 关键词过滤：任何原因（ImportError / 磁盘满 / 权限）导致
    「豆包出片了但没存到本地」，用户的成片都还在 hub 产物目录里，
    都应该能一键补回 —— 补回不消耗额度，也不用重新生成。
    """
    rows = query(
        "SELECT id, provider_task_id, error, result, created_at FROM tasks "
        "WHERE provider='doubao' AND status='failed' "
        "AND provider_task_id IS NOT NULL AND provider_task_id <> '' "
        "ORDER BY created_at DESC")
    print(f"失败的豆包任务 {len(rows)} 条")
    fixed = 0
    missing = []
    for t in rows:
        prov = t["provider_task_id"]
        f = find_video(prov)
        if not f:
            missing.append((t["id"], prov, (t["error"] or "")[:60]))
            continue
        data = f.read_bytes()
        fid = new_id()
        dest = FILES_DIR / f"{fid}.mp4"
        dest.write_bytes(data)
        execute(
            "INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
            (fid, f.name, "video/mp4", "video", len(data), str(dest), now()),
        )
        execute(
            "UPDATE tasks SET status='done', file_id=?, error=NULL, "
            "result=?, updated_at=? WHERE id=?",
            (fid, '{"video_name": "%s", "restored": true}' % f.name, now(), t["id"]),
        )
        fixed += 1
        print(f"  ✓ {t['id']} 已补回：{f.name}（{len(data) / 1048576:.1f} MB）→ file_id={fid}")

    if missing:
        print(f"\n没有成片可补的失败任务 {len(missing)} 条（确实是生成失败，不是丢片）：")
        for tid, prov, err in missing[:10]:
            print(f"  - {tid}（hub {prov}）{err}")
    print(f"\n补齐 {fixed} 条")


if __name__ == "__main__":
    main()
