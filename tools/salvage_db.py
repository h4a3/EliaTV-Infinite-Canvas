# -*- coding: utf-8 -*-
"""从 SQLite 主库文件的空闲页里，把被误删的 canvases / nodes / edges 记录捞回来。

背景（2026-10-25 事故）：探针清理脚本误删了用户自己的 120 多张画布。
删除只改了 b-tree，**行数据本身仍留在文件里**（freelist 页），直到被新数据覆盖。

做法：直接按 SQLite 的 record 格式扫全文件
  payload = varint(header_size) + varint(serial_type)*N + values
对每条能解出「像 canvases / nodes / edges 行」的记录收集出来，最后重建回数据库。

用法：
  python tools/salvage_db.py            # 扫描并报告
  python tools/salvage_db.py --apply    # 扫描 + 写回 data/workbench.db
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import struct
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
DB = os.path.join(DATA, "workbench.db")
WAL = DB + "-wal"
OUT = os.path.join(DATA, "recovery")

HEX12 = re.compile(r"^[0-9a-f]{12}$")
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")


def read_varint(buf: bytes, off: int):
    """返回 (值, 消耗的字节数)。⚠️ 第二个返回值是**长度**不是绝对位置 ——
    之前这里返回绝对位置，调用方拿它跟 hsize（长度）比，永远不等 → 解析全失败。"""
    v = 0
    for i in range(9):
        if off + i >= len(buf):
            return None, 0
        b = buf[off + i]
        if i == 8:
            return ((v << 8) | b), 9
        v = (v << 7) | (b & 0x7F)
        if not (b & 0x80):
            return v, i + 1
    return None, 0


def serial_size(t: int):
    if t in (0, 8, 9):
        return 0
    if t == 1:
        return 1
    if t == 2:
        return 2
    if t == 3:
        return 3
    if t == 4:
        return 4
    if t == 5:
        return 6
    if t in (6, 7):
        return 8
    if t >= 12:
        return (t - 12) // 2
    return None


def parse_record(payload: bytes):
    """返回 (values, ncols) 或 None。"""
    hsize, n = read_varint(payload, 0)
    if hsize is None or hsize < 2 or hsize > len(payload):
        return None
    types = []
    q = n
    while q < hsize:
        t, adv = read_varint(payload, q)
        if t is None or not adv:
            return None
        types.append(t)
        q += adv
    vals = []
    r = hsize
    for t in types:
        sz = serial_size(t)
        if sz is None:
            return None
        if r + sz > len(payload):
            return None
        if t == 0:
            vals.append(None)
        elif t == 8:
            vals.append(0)
        elif t == 9:
            vals.append(1)
        elif t >= 13 and t % 2 == 1:
            vals.append(payload[r:r + sz].decode("utf-8", "replace"))
        elif t >= 12 and t % 2 == 0:
            vals.append(payload[r:r + sz])
        else:
            # 整数/浮点
            raw = payload[r:r + sz]
            try:
                vals.append(int.from_bytes(raw, "big", signed=True) if sz else 0)
            except Exception:
                vals.append(raw)
        r += sz
    return vals


def scan_file(path: str):
    blob = open(path, "rb").read()
    canvases = {}
    nodes = {}
    edges = {}
    _dbg = [0]
    n = len(blob)
    i = 0
    while i < n - 4:
        # ⚠️ 这里的第二个返回值是「varint 长度」，**不能**用 n（n 是文件长度）——
        #    之前写成 `hsize, n = ...` 把文件长度覆盖成 1，循环第一次迭代就退出了。
        hsize, hdr = read_varint(blob, i)
        if hsize is None or not (4 <= hsize <= 400) or hdr >= hsize:
            i += 1
            continue
        # serial types 紧跟 hsize 之后（相对偏移）
        types = []
        q = hdr
        ok = True
        while q < hsize:
            t, adv = read_varint(blob, i + q)
            if t is None or not adv or serial_size(t) is None:
                ok = False
                break
            types.append(t)
            q += adv
        if not ok or not types:
            i += 1
            continue
        # 计算 payload 总长
        total = 0
        for t in types:
            total += serial_size(t)
        end = hsize + total
        if end > n:
            i += 1
            continue
        vals = parse_record(blob[i:end])
        if vals is None:
            i += 1
            continue
        _dbg[0] += 1
        # —— 分类 ——
        if len(vals) >= 5 and isinstance(vals[0], str) and HEX12.match(vals[0] or "") \
                and isinstance(vals[1], str) and isinstance(vals[2], str) and vals[2].startswith("{") \
                and isinstance(vals[3], str) and ISO.match(vals[3] or ""):
            cid = vals[0]
            canvases[cid] = {
                "id": cid,
                "name": vals[1],
                "viewport": vals[2],
                "created_at": vals[3],
                "updated_at": vals[4] if isinstance(vals[4], str) else vals[3],
            }
        elif len(vals) >= 6 and isinstance(vals[0], str) and HEX12.match(vals[0] or "") \
                and isinstance(vals[1], str) and HEX12.match(vals[1] or "") \
                and isinstance(vals[2], str) and vals[2] in ("text", "image", "video", "audio", "script", "batch") \
                and isinstance(vals[4], str):
            nid = vals[0]
            nodes[nid] = {
                "id": nid, "canvas_id": vals[1], "type": vals[2],
                "x": vals[3], "y": vals[4],
                "width": vals[5] if len(vals) > 5 else None,
                "height": vals[6] if len(vals) > 6 else None,
                "data": vals[7] if len(vals) > 7 and isinstance(vals[7], str) else "{}",
                "meta": vals[8] if len(vals) > 8 and isinstance(vals[8], str) else "{}",
            }
        elif len(vals) >= 4 and isinstance(vals[0], str) and HEX12.match(vals[0] or "") \
                and isinstance(vals[1], str) and HEX12.match(vals[1] or ""):
            edges[vals[0]] = {
                "id": vals[0], "source": vals[1], "target": vals[2],
                "source_handle": vals[3] if isinstance(vals[3], str) else None,
                "target_handle": vals[4] if len(vals) > 4 and isinstance(vals[4], str) else None,
            }
        i += 1
    print('  [调试] 成功解析记录数:', _dbg[0])
    return canvases, nodes, edges


def main():
    os.makedirs(OUT, exist_ok=True)
    apply_ = "--apply" in sys.argv
    canvases, nodes, edges = scan_file(DB)
    print(f"从主库空闲页捞到：画布 {len(canvases)} 张 / 节点 {len(nodes)} 个 / 连线 {len(edges)} 条")

    # 和现存的比一下，缺哪些
    con = sqlite3.connect(DB)
    live_c = {r[0]: r[1] for r in con.execute("select id,name from canvases")}
    live_n = {r[0] for r in con.execute("select id from nodes")}
    live_e = {r[0] for r in con.execute("select id from edges")}
    con.close()
    miss_c = {k: v for k, v in canvases.items() if k not in live_c}
    miss_n = {k: v for k, v in nodes.items() if k not in live_n}
    miss_e = {k: v for k, v in edges.items() if k not in live_e}
    print(f"其中**现库没有**的：画布 {len(miss_c)} / 节点 {len(miss_n)} / 连线 {len(miss_e)}")
    for v in list(miss_c.values())[:12]:
        print(f"   - {v['name']}  ({v['id']}, {v['created_at']})")

    if not apply_:
        print("\n（只扫描，未写回。要写回请加 --apply）")
        return
    # —— 写回 ——
    stamp = time.strftime("%Y%m%d_%H%M%S")
    shutil.copyfile(DB, os.path.join(OUT, f"workbench_before_salvage_{stamp}.db"))
    con = sqlite3.connect(DB)
    con.execute("PRAGMA foreign_keys=OFF")
    ccols = {r[1] for r in con.execute("PRAGMA table_info(canvases)")}
    ncols = {r[1] for r in con.execute("PRAGMA table_info(nodes)")}
    ecols = {r[1] for r in con.execute("PRAGMA table_info(edges)")}
    print("canvases 列:", sorted(ccols))
    print("nodes 列:", sorted(ncols))
    print("edges 列:", sorted(ecols))
    for v in miss_c.values():
        keys = ["id", "name", "viewport", "created_at", "updated_at"]
        keys = [k for k in keys if k in ccols]
        con.execute(f"insert or ignore into canvases({','.join(keys)}) values({','.join('?' * len(keys))})",
                    tuple(v[k] for k in keys))
    for v in miss_n.values():
        row = {k: v.get(k) for k in ncols}
        row.setdefault("data", "{}")
        keys = [k for k in ncols if k in row]
        con.execute(f"insert or ignore into nodes({','.join(keys)}) values({','.join('?' * len(keys))})",
                    tuple(row.get(k) for k in keys))
    for v in miss_e.values():
        row = {k: v.get(k) for k in ecols}
        keys = [k for k in ecols if k in row]
        con.execute(f"insert or ignore into edges({','.join(keys)}) values({','.join('?' * len(keys))})",
                    tuple(row.get(k) for k in keys))
    con.commit()
    con.close()
    print(f"\n已写回：画布 {len(miss_c)} / 节点 {len(miss_n)} / 连线 {len(miss_e)}")
    print(f"备份：{os.path.join(OUT, f'workbench_before_salvage_{stamp}.db')}")


if __name__ == "__main__":
    main()
