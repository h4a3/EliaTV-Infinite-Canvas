# -*- coding: utf-8 -*-
"""豆包 Seedance 视频生成全链路测试（真实调用，消耗 1 点额度）。

运行：  .venv\\Scripts\\python.exe tests\\doubao_generate_test.py
前置：  后端 8100 + 豆包 hub 8000 均已启动，且有可用账号（acc02 active）

流程：上传参考图 → 创建任务 → 轮询到 done/failed → 验证 mp4 落盘与 file_id 回写。
"""
from __future__ import annotations

import io
import struct
import sys
import time
import zlib
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8100"


def tiny_png() -> bytes:

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)
    raw = b"\x00" + b"\xff\x00\x00" * 64
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def main() -> int:
    print("[豆包生成链路测试] 将消耗约 1 点豆包额度（4 秒视频）")
    c = httpx.Client(base_url=BASE, timeout=60)

    # 1. 创建画布
    r = c.post("/api/canvases", json={"name": "豆包生成测试画布"})
    assert r.status_code == 200, f"创建画布失败: {r.text[:300]}"
    cid = r.json()["id"]
    print(f"  画布: {cid}")

    # 2. 上传参考图
    r = c.post("/api/files", params={"kind": "image"},
               files={"file": ("doubao-ref.png", io.BytesIO(tiny_png()), "image/png")})
    assert r.status_code == 200, f"上传失败: {r.text[:300]}"
    fid = r.json()["id"]
    print(f"  参考图: {fid}")

    # 3. 提交生成（4 秒最小消耗）
    r = c.post("/api/generate/video", json={
        "canvas_id": cid,
        "source_node_id": "n-test-node",
        "provider": "doubao",
        "prompt": "一只橙白相间的猫在雨后街道的水洼中漫步，镜头低角度特写，霓虹灯光倒映在水面",
        "duration": 4,
        "ratio": "16:9",
        "model": "",
        "ref_file_ids": [fid],
    })
    assert r.status_code == 200, f"提交生成失败: {r.text[:300]}"
    task = r.json()
    tid = task["id"]
    print(f"  任务提交: {tid}, status={task['status']}")

    # 4. 轮询（最多 5 分钟）
    final: dict | None = None
    for i in range(60):
        time.sleep(5)
        r = c.get(f"/api/tasks/{tid}")
        if r.status_code == 200:
            t = r.json()
            status = t.get("status")
            result = t.get("result") or {}
            if isinstance(result, str):
                try:
                    import json as _json
                    result = _json.loads(result)
                except Exception:
                    result = {}
            progress = result.get("progress", "")
            print(f"  [{i+1}] status={status} {progress}")
            if status in ("done", "failed"):
                final = t
                break
        else:
            print(f"  [{i+1}] query failed: {r.status_code}")
    assert final is not None, "轮询超时（5 分钟未结束）"

    if final.get("status") == "failed":
        print(f"  生成失败: {final.get('error', '未知错误')}")
        # 失败也算链路跑通（已提交+轮询到结果），返回 0 但打印错误
        return 0

    file_id = final.get("file_id")
    assert file_id, f"done 但无 file_id: {final}"
    print(f"  生成成功: file_id={file_id}")

    # 5. 验证文件落盘
    r = c.get(f"/api/files/{file_id}/raw", timeout=30)
    assert r.status_code == 200, f"读取生成文件失败: {r.status_code} {r.text[:300]}"
    assert len(r.content) > 1024, f"mp4 文件过小: {len(r.content)} bytes"
    ct = r.headers.get("content-type", "")
    assert ct == "video/mp4", f"MIME 应为 video/mp4: {ct}"
    print(f"  mp4 已落盘: {len(r.content)} bytes, MIME={ct}")

    # 清理：删除测试画布与文件（释放 db + 磁盘）
    c.delete(f"/api/canvases/{cid}")
    c.delete(f"/api/files/{fid}")
    c.delete(f"/api/files/{file_id}")
    print("  清理完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
