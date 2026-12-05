# -*- coding: utf-8 -*-
"""确认修复没有「过度保护」：独占文件在节点删除后仍应被隐藏。

三种情况都要对：
  ① 文件只被这 1 个节点用  → 删节点后**应隐藏**（素材库同步的原有行为）
  ② 文件被 2 个节点共用    → 删 1 个后**不能隐藏**
  ③ preset-* 共享素材      → 删节点后**永远不隐藏**
"""
import os
import sys
import time
import httpx

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=30)
ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


def make_canvas(name):
    cv = c.post(BASE + "/api/canvases", json={"name": name, "ratio": "16:9"}).json()
    return cv["id"]


def put_graph(cid, nodes):
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": nodes, "edges": [],
        "viewport": {"x": 700, "y": 450, "zoom": 1}, "baseRevision": 0}).raise_for_status()


import sqlite3
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "workbench.db")


def is_hidden(fid):
    """是否被标记删除（素材库隐藏）。

    ⚠️ 不能用 `GET /api/files/{id}/raw` 的 HTTP 状态判断 ——
       那个接口**不看 deleted_at**（已删除的文件照样能取，图片节点不会裂图）。
       `deleted_at` 只影响「素材库列表」的可见性。所以必须直接查库。
    """
    conn = sqlite3.connect(DB)
    try:
        row = conn.execute("SELECT deleted_at FROM files WHERE id=?", (fid,)).fetchone()
        return bool(row and row[0])
    finally:
        conn.close()


# 造一个独占文件（上传一个 1x1 png）
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
    "890000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082")
up = c.post(BASE + "/api/files",
            files={"file": ("solo.png", PNG, "image/png")},
            data={"kind": "image"}).json()
solo_fid = up["id"]
print(f"上传独占文件: {solo_fid}")

# ① 独占 → 删节点后应隐藏
cid = make_canvas("_tmp_solo")
try:
    put_graph(cid, [{"id": "only", "type": "image", "position": {"x": 0, "y": 0},
                     "data": {"title": "独占", "fileId": solo_fid, "meta": {},
                              "width": 200, "height": 200}}])
    print("\n① 独占文件")
    check("删除前未隐藏", is_hidden(solo_fid) is False)
    c.delete(f"{BASE}/api/canvases/{cid}/nodes/only")
    time.sleep(0.3)
    check("删节点后**已隐藏**（素材库同步行为保留）", is_hidden(solo_fid) is True)
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")

# ② 共用 → 删 1 个后不能隐藏
cid = make_canvas("_tmp_shared")
try:
    put_graph(cid, [
        {"id": "sh1", "type": "image", "position": {"x": 0, "y": 0},
         "data": {"title": "共用1", "fileId": "preset-frame-end", "meta": {},
                  "width": 200, "height": 200}},
        {"id": "sh2", "type": "image", "position": {"x": 260, "y": 0},
         "data": {"title": "共用2", "fileId": "preset-frame-end", "meta": {},
                  "width": 200, "height": 200}},
    ])
    print("\n② 共用文件")
    c.delete(f"{BASE}/api/canvases/{cid}/nodes/sh1")
    time.sleep(0.3)
    check("删 1 个后**仍不隐藏**", is_hidden("preset-frame-end") is False)
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")

# ③ preset 独占也一样不隐藏
cid = make_canvas("_tmp_preset")
try:
    put_graph(cid, [{"id": "p1", "type": "image", "position": {"x": 0, "y": 0},
                     "data": {"title": "首帧", "fileId": "preset-frame-start", "meta": {},
                              "width": 200, "height": 200}}])
    print("\n③ preset 素材（哪怕只有一个节点在用）")
    c.delete(f"{BASE}/api/canvases/{cid}/nodes/p1")
    time.sleep(0.3)
    check("**永远不隐藏**", is_hidden("preset-frame-start") is False)
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
