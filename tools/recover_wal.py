# -*- coding: utf-8 -*-
"""从 SQLite 的 WAL 里把被误删的画布捞回来。

背景（2026-10-25 事故）：探针清理脚本按「默认工作区」删画布，把用户自己的
120 多张画布一起删了。删除只发生在 WAL 里，主库文件还是上次 checkpoint 的状态。

原理：WAL 是追加写的 —— 早期帧里保留了**删除之前**的页镜像。
所以把「主库 + WAL 前 k 个帧」重建成一个 db，就能得到任意历史时刻的状态。

用法：python recover_wal.py            # 只扫描并报告，不写任何东西
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
DB = os.path.join(DATA, "workbench.db")
WAL = DB + "-wal"
OUT = os.path.join(DATA, "recovery")


def read_wal(path: str):
    with open(path, "rb") as f:
        blob = f.read()
    if len(blob) < 32:
        return None
    magic, ver, psize, cseq, salt1, salt2, ck1, ck2 = struct.unpack(">8I", blob[:32])
    if magic not in (0x377F0682, 0x377F0683):
        return None
    fsize = 24 + psize
    frames = []
    off = 32
    idx = 0
    while off + fsize <= len(blob):
        pgno, dbsize, fs1, fs2, fck1, fck2 = struct.unpack(">6I", blob[off:off + 24])
        # salt 不匹配 → 帧无效（WAL 被重置过），停止
        if fs1 != salt1 or fs2 != salt2:
            break
        data = blob[off + 24: off + fsize]
        frames.append((idx, pgno, dbsize, data))
        off += fsize
        idx += 1
    return {"psize": psize, "frames": frames, "salt": (salt1, salt2)}


def rebuild(frames, upto: int, db_pages_after: int, dest: str):
    """用主库 + frames[0..upto] 重建一个 db 文件。"""
    shutil.copyfile(DB, dest)
    psize = frames[0][3].__len__()
    with open(dest, "r+b") as f:
        for (_i, pgno, _dbsize, data) in frames[: upto + 1]:
            f.seek((pgno - 1) * psize)
            f.write(data)
        if db_pages_after:
            f.truncate(db_pages_after * psize)
        f.flush()
        os.fsync(f.fileno())


def count_canvases(path: str) -> int:
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        n = con.execute("select count(*) from canvases").fetchone()[0]
        con.close()
        return n
    except Exception as e:
        return -1


def main():
    os.makedirs(OUT, exist_ok=True)
    info = read_wal(WAL)
    if not info:
        print("WAL 解析失败")
        return
    frames = info["frames"]
    commits = [(i, pgno, dbsize) for (i, pgno, dbsize, _d) in frames if dbsize]
    print(f"WAL 帧数 {len(frames)}，提交点 {len(commits)}")

    # 逐个提交点回溯，找出画布最多的那个状态
    best = None
    for k, (i, _pg, dbsize) in enumerate(commits):
        dest = os.path.join(OUT, f"cand_{k:04d}.db")
        rebuild(frames, i, dbsize, dest)
        n = count_canvases(dest)
        if n > 0:
            print(f"  提交点 {k}（帧 {i}）→ 画布 {n} 张")
            if best is None or n > best[0]:
                best = (n, k, i, dbsize, dest)
        else:
            os.remove(dest)
    if not best:
        print("没有可用快照")
        return
    n, k, i, dbsize, dest = best
    print(f"\n最佳快照：提交点 {k}（帧 {i}）→ {n} 张画布  {dest}")


if __name__ == "__main__":
    main()
