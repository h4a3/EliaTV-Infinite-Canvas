# -*- coding: utf-8 -*-
"""把被误删的 canvases / nodes / edges 从 SQLite 主库的空闲页里捞回来。

原理：DELETE 只改 b-tree，行数据本身仍留在文件里（freelist 页）。
做法：按 SQLite record 格式逐字节扫描全文件，识别出各表的行记录。

（这份实现的解析逻辑已用单条记录逐字节核对过：canvases 行的
 payload = varint(hsize) + serial_types + [id, name, viewport, created_at, updated_at, ...]）

用法：
  python tools/salvage2.py            # 只扫描报告
  python tools/salvage2.py --apply    # 扫描 + 写回 workbench.db
"""
from __future__ import annotations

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
OUT = os.path.join(DATA, "recovery")

HEX12 = re.compile(r"^[0-9a-f]{12}$")
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
NODE_TYPES = {"text", "image", "video", "audio", "script", "batch", "group"}


def rv(buf: bytes, off: int):
    """读 varint → (值, 字节数)。"""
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


def ssize(t: int):
    if t in (0, 8, 9):
        return 0
    if t in (1, 2, 3, 4):
        return t
    if t == 5:
        return 6
    if t in (6, 7):
        return 8
    if t >= 12:
        return (t - 12) // 2
    return None


def decode_record(payload: bytes):
    hsize, hdr = rv(payload, 0)
    if hsize is None or hsize < 2 or hsize > len(payload):
        return None
    types = []
    q = hdr
    while q < hsize:
        t, adv = rv(payload, q)
        if t is None or not adv or ssize(t) is None:
            return None
        types.append(t)
        q += adv
    vals = []
    r = hsize
    for t in types:
        sz = ssize(t)
        if r + sz > len(payload):
            return None
        if t == 0:
            vals.append(None)
        elif t == 8:
            vals.append(0)
        elif t == 9:
            vals.append(1)
        elif t >= 13:
            vals.append(payload[r:r + sz].decode("utf-8", "replace"))
        elif t >= 12:
            vals.append(payload[r:r + sz])
        else:
            raw = payload[r:r + sz]
            try:
                vals.append(int.from_bytes(raw, "big", signed=True) if sz else 0)
            except Exception:
                vals.append(None)
        r += sz
    return vals


def scan(blob: bytes):
    canvases, nodes, edges = {}, {}, {}
    n = len(blob)
    i = 0
    while i < n - 4:
        hsize, hdr = rv(blob, i)
        if hsize is None or hsize < 4 or hsize > 400 or hdr >= hsize:
            i += 1
            continue
        types = []
        q = hdr
        ok = True
        while q < hsize:
            t, adv = rv(blob, i + q)
            if t is None or not adv or ssize(t) is None:
                ok = False
                break
            types.append(t)
            q += adv
        if not ok or not types:
            i += 1
            continue
        total = sum(ssize(t) for t in types)
        # ⚠️ end 是相对长度，切片要 blob[i:i+end]（写成 blob[i:end] 会切出空片）
        end = hsize + total
        if i + end > n:
            i += 1
            continue
        vals = decode_record(blob[i:i + end])
        if vals is None:
            i += 1
            continue
        # canvases: id, name, viewport, created_at, updated_at
        if (len(vals) >= 5 and isinstance(vals[0], str) and HEX12.match(vals[0] or "")
                and isinstance(vals[1], str) and isinstance(vals[2], str)
                and vals[2].startswith("{") and isinstance(vals[3], str) and ISO.match(vals[3] or "")):
            cid = vals[0]
            canvases[cid] = {
                "id": cid, "name": vals[1], "viewport": vals[2],
                "created_at": vals[3],
                "updated_at": vals[4] if isinstance(vals[4], str) else vals[3],
            }
        # nodes: id, canvas_id, type, x, y, width, height, title, content, file_id, meta, created_at, updated_at
        #   ⚠️ 节点 id 不是定长 12 位（n1 / x1 / srXXXX 都可能）→ 只校验 canvas_id
        elif (len(vals) >= 9 and isinstance(vals[0], str) and 1 <= len(vals[0]) <= 48
                and isinstance(vals[1], str) and HEX12.match(vals[1] or "")
                and isinstance(vals[2], str) and vals[2] in NODE_TYPES
                and isinstance(vals[8], str)):
            nid = vals[0]
            nodes[nid] = {
                "id": nid, "canvas_id": vals[1], "type": vals[2],
                "x": vals[3] if isinstance(vals[3], (int, float)) else 0,
                "y": vals[4] if isinstance(vals[4], (int, float)) else 0,
                "width": vals[5] if isinstance(vals[5], (int, float)) else None,
                "height": vals[6] if isinstance(vals[6], (int, float)) else None,
                "title": vals[7] if isinstance(vals[7], str) else "",
                "content": vals[8],
                "file_id": vals[9] if len(vals) > 9 and isinstance(vals[9], str) else None,
                "meta": vals[10] if len(vals) > 10 and isinstance(vals[10], str) else "{}",
                "created_at": vals[11] if len(vals) > 11 and isinstance(vals[11], str) else "",
                "updated_at": vals[12] if len(vals) > 12 and isinstance(vals[12], str) else "",
                "parent_id": vals[13] if len(vals) > 13 and isinstance(vals[13], str) else None,
                "color_key": vals[14] if len(vals) > 14 and isinstance(vals[14], str) else None,
            }
        # edges: id, canvas_id, source, target, source_handle, target_handle
        elif (len(vals) >= 4 and isinstance(vals[0], str) and 1 <= len(vals[0]) <= 48
                and isinstance(vals[1], str) and HEX12.match(vals[1] or "")
                and isinstance(vals[2], str) and isinstance(vals[3], str)):
            eid = vals[0]
            edges[eid] = {
                "id": eid, "canvas_id": vals[1], "source": vals[2], "target": vals[3],
                "source_handle": vals[4] if len(vals) > 4 and isinstance(vals[4], str) else None,
                "target_handle": vals[5] if len(vals) > 5 and isinstance(vals[5], str) else None,
            }
        i += 1
    return canvases, nodes, edges


def main():
    os.makedirs(OUT, exist_ok=True)
    apply_ = "--apply" in sys.argv
    blob = open(DB, "rb").read()
    canvases, nodes, edges = scan(blob)
    print(f"扫到：画布 {len(canvases)} / 节点 {len(nodes)} / 连线 {len(edges)}")

    con = sqlite3.connect(DB)
    live_c = {r[0] for r in con.execute("select id from canvases")}
    live_n = {r[0] for r in con.execute("select id from nodes")}
    live_e = {r[0] for r in con.execute("select id from edges")}
    cols = {t: [r[1] for r in con.execute(f"PRAGMA table_info({t})")] for t in ("canvases", "nodes", "edges")}
    con.close()
    miss_c = {k: v for k, v in canvases.items() if k not in live_c}
    miss_n = {k: v for k, v in nodes.items() if k not in live_n}
    miss_e = {k: v for k, v in edges.items() if k not in live_e}
    print(f"现库缺失：画布 {len(miss_c)} / 节点 {len(miss_n)} / 连线 {len(miss_e)}")
    for v in list(miss_c.values())[:10]:
        print(f"   - {v['name']}  ({v['id']}, {v['created_at']})")

    if not apply_:
        print("\n（只扫描，未写回。加 --apply 写回）")
        return
    # ⚠️ 严格自洽过滤：空闲页里有很多**误判**的记录（别的表的长得像）。
    #   · 节点：canvas_id 必须是一张**存在的**画布
    #   · 连线：source / target 必须都是**存在的**节点
    #   否则写回去会变成一堆指向空气的孤儿节点/连线，比不写还糟。
    ok_c = set(miss_c) | live_c
    miss_n = {k: v for k, v in miss_n.items() if v.get("canvas_id") in ok_c}
    ok_n = set(miss_n) | live_n
    miss_e = {k: v for k, v in miss_e.items() if v.get("source") in ok_n and v.get("target") in ok_n}
    print(f"过滤后：画布 {len(miss_c)} / 节点 {len(miss_n)} / 连线 {len(miss_e)}")

    stamp = time.strftime("%Y%m%d_%H%M%S")
    shutil.copyfile(DB, os.path.join(OUT, f"workbench_before_salvage_{stamp}.db"))
    con = sqlite3.connect(DB)
    con.execute("PRAGMA foreign_keys=OFF")
    for t, rows in (("canvases", miss_c), ("nodes", miss_n), ("edges", miss_e)):
        cl = cols[t]
        for v in rows.values():
            # ⚠️ 只写**确实有值**的列：其它列交给表默认值。
            #    之前把 workspace/ws_flag 写成 None → 违反 NOT NULL → insert or ignore
            #    静默跳过 → 109 张画布一张都没进去（节点进去了，画布没进）。
            row = {k: v[k] for k in cl if k in v and v[k] is not None}
            if t == "nodes":
                if "meta" in cl and not row.get("meta"):
                    row["meta"] = "{}"
                if "content" in cl and row.get("content") is None:
                    row["content"] = ""
                if "title" in cl and row.get("title") is None:
                    row["title"] = ""
            keys = [k for k in cl if k in row]
            if not keys:
                continue
            con.execute(f"insert or ignore into {t}({','.join(keys)}) values({','.join('?' * len(keys))})",
                        tuple(row.get(k) for k in keys))
    con.commit()
    con.close()
    print(f"\n已写回：画布 {len(miss_c)} / 节点 {len(miss_n)} / 连线 {len(miss_e)}")
    print(f"写回前备份：{os.path.join(OUT, f'workbench_before_salvage_{stamp}.db')}")


if __name__ == "__main__":
    main()
