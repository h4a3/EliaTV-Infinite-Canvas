# -*- coding: utf-8 -*-
"""AI 无限画布工作台 · 后端接口冒烟测试。

运行：  .venv\\Scripts\\python.exe tests\\smoke_test.py
前置：  后端已在 127.0.0.1:8100 启动（豆包 hub 可选）

覆盖：健康检查 / 画布 CRUD / 整图持久化往返（含中文）/ 设置读写 /
      文件上传下载删除 / hub 代理 / 生成模型与任务 / DeepSeek 账号 / 静态首页。
"""
from __future__ import annotations

import io
import struct
import sys
import zlib
from typing import Any

import httpx

BASE = "http://127.0.0.1:8100"
PASS: list[str] = []
FAIL: list[str] = []
SKIP: list[str] = []


def check(name: str, cond: bool, detail: Any = "") -> None:
    if cond:
        PASS.append(name)
        print(f"  [PASS] {name}")
    else:
        FAIL.append(f"{name} :: {detail}")
        print(f"  [FAIL] {name} :: {detail}")


def skip(name: str, why: str) -> None:
    SKIP.append(f"{name} :: {why}")
    print(f"  [SKIP] {name} :: {why}")


def tiny_png() -> bytes:
    """生成一张 1x1 的合法 PNG，用于上传测试。"""

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    raw = b"\x00\xff\x00\x00"
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def main() -> int:
    c = httpx.Client(base_url=BASE, timeout=15)

    print("\n== 1. 健康检查 ==")
    r = c.get("/api/health")
    check("health 200", r.status_code == 200, r.text[:120])
    check("health 内容", r.json().get("ok") is True, r.text[:120])

    print("\n== 2. 画布 CRUD ==")
    r = c.post("/api/canvases", json={"name": "冒烟测试画布"})
    check("创建画布 200", r.status_code == 200, r.text[:200])
    canvas = r.json() if r.status_code == 200 else {}
    cid = canvas.get("id", "")
    check("返回画布 id", bool(cid), str(canvas)[:200])

    r = c.get("/api/canvases")
    check("画布列表 200", r.status_code == 200, r.text[:200])
    check("新画布在列表中",
          any(x["id"] == cid for x in r.json().get("canvases", [])), r.text[:200])

    r = c.patch(f"/api/canvases/{cid}", json={"name": "冒烟测试画布-已重命名"})
    check("重命名 200", r.status_code == 200, r.text[:200])
    check("重命名生效",
          r.status_code == 200 and r.json().get("name") == "冒烟测试画布-已重命名",
          r.text[:200])

    print("\n== 3. 整图持久化往返（含中文 / 视口） ==")
    graph = {
        "nodes": [
            {"id": "n1", "type": "text", "position": {"x": 10.5, "y": 20.5},
             "data": {"title": "分镜一", "content": "一个少年在雨中奔跑，镜头跟随——中文测试",
                      "fileId": None, "meta": {"provider": "doubao"},
                      "width": 320, "height": 180}},
            {"id": "n2", "type": "video", "position": {"x": 400, "y": 20},
             "data": {"title": "视频", "content": "", "fileId": None,
                      "meta": {}, "width": 360, "height": 240}},
        ],
        "edges": [{"id": "e1", "source": "n1", "target": "n2",
                   "sourceHandle": None, "targetHandle": None}],
        "viewport": {"x": 33.25, "y": -12.5, "zoom": 0.75},
    }
    r = c.put(f"/api/canvases/{cid}/graph", json=graph)
    check("PUT graph 200", r.status_code == 200, r.text[:200])
    check("PUT graph 计数正确",
          r.status_code == 200 and r.json().get("nodes") == 2 and r.json().get("edges") == 1,
          r.text[:200])

    r = c.get(f"/api/canvases/{cid}/graph")
    check("GET graph 200", r.status_code == 200, r.text[:200])
    g = r.json() if r.status_code == 200 else {}
    nodes = g.get("nodes", [])
    check("节点数一致", len(nodes) == 2, str(g)[:300])
    n1 = next((n for n in nodes if n["id"] == "n1"), {})
    check("中文内容往返无乱码",
          n1.get("data", {}).get("content") == "一个少年在雨中奔跑，镜头跟随——中文测试",
          str(n1)[:300])
    check("中文标题往返无乱码", n1.get("data", {}).get("title") == "分镜一", str(n1)[:300])
    check("节点坐标往返", n1.get("position") == {"x": 10.5, "y": 20.5}, str(n1)[:300])
    check("meta JSON 往返", n1.get("data", {}).get("meta") == {"provider": "doubao"},
          str(n1)[:300])
    check("连线往返", len(g.get("edges", [])) == 1
          and g["edges"][0]["source"] == "n1" and g["edges"][0]["target"] == "n2",
          str(g.get("edges"))[:300])
    check("视口往返", g.get("viewport") == {"x": 33.25, "y": -12.5, "zoom": 0.75},
          str(g.get("viewport"))[:200])

    print("\n== 4. 设置读写 ==")
    r = c.get("/api/settings")
    check("GET settings 200", r.status_code == 200, r.text[:200])
    s = r.json() if r.status_code == 200 else {}
    check("设置含两个分组",
          all(k in s for k in ("hub", "deepseek")), str(s)[:300])
    check("默认 hub 地址", s.get("hub", {}).get("base_url") == "http://127.0.0.1:8000",
          str(s.get("hub"))[:200])
    # 注意：本测试直接跑在真实后端上，写完必须还原，避免污染用户配置
    orig_hub = s.get("hub", {}).get("base_url") or "http://127.0.0.1:8000"
    r = c.put("/api/settings/hub", json={"value": {"base_url": "http://127.0.0.1:8123"}})
    check("PUT settings 200", r.status_code == 200, r.text[:200])
    r = c.get("/api/settings")
    check("设置写入持久化",
          r.status_code == 200 and r.json().get("hub", {}).get("base_url") == "http://127.0.0.1:8123",
          r.text[:200])
    c.put("/api/settings/hub", json={"value": {"base_url": orig_hub}})
    r = c.get("/api/settings")
    check("设置已还原",
          r.status_code == 200 and r.json().get("hub", {}).get("base_url") == orig_hub,
          r.text[:200])

    print("\n== 5. 文件上传 / 读取 / 删除 ==")
    png = tiny_png()
    r = c.post("/api/files", params={"kind": "image"},
               files={"file": ("冒烟测试图.png", io.BytesIO(png), "image/png")})
    check("上传图片 200", r.status_code == 200, r.text[:300])
    fid = r.json().get("id", "") if r.status_code == 200 else ""
    check("上传返回 file id", bool(fid), r.text[:300])
    check("上传记录中文文件名",
          r.status_code == 200 and r.json().get("name") == "冒烟测试图.png", r.text[:300])
    if fid:
        r = c.get(f"/api/files/{fid}/raw")
        check("读取原图 200", r.status_code == 200, r.text[:200])
        check("原图字节一致", r.status_code == 200 and r.content == png,
              f"{len(r.content)}B vs {len(png)}B")
        check("原图 MIME 正确", r.headers.get("content-type") == "image/png",
              str(r.headers.get("content-type")))
    r = c.post("/api/files", params={"kind": "audio"},
               files={"file": ("冒烟测试音.wav", io.BytesIO(b"RIFFfake"), "audio/wav")})
    check("上传音频 200", r.status_code == 200, r.text[:300])
    aid = r.json().get("id", "") if r.status_code == 200 else ""
    r = c.post("/api/files", params={"kind": "audio"},
               files={"file": ("x.txt", io.BytesIO(b"nope"), "text/plain")})
    check("音频接口拒绝 txt", r.status_code == 400, f"{r.status_code} {r.text[:150]}")
    r = c.post("/api/files", params={"kind": "image"},
               files={"file": ("x.txt", io.BytesIO(b"nope"), "text/plain")})
    check("图片接口拒绝 txt", r.status_code == 400, f"{r.status_code} {r.text[:150]}")
    if aid:
        check("删除音频 200", c.delete(f"/api/files/{aid}").status_code == 200)
    if fid:
        r = c.delete(f"/api/files/{fid}")
        check("删除文件 200", r.status_code == 200, r.text[:200])
        r = c.get(f"/api/files/{fid}/raw")
        check("删除后不可读", r.status_code == 404, f"{r.status_code}")

    print("\n== 6. 豆包 hub 代理 ==")
    try:
        r = c.get("/api/hub/state", timeout=5)
        check("hub state 200", r.status_code == 200, r.text[:300])
        accs = r.json().get("accounts", []) if r.status_code == 200 else []
        check("账号列表字段完整",
              all(k in a for a in accs for k in ("id", "nickname", "status", "quota_limit")),
              str(accs)[:300])
        print(f"        hub 账号数：{len(accs)}"
              + "".join(f"\n          {a['id']} {a['nickname']} "
                        f"status={a['status']} 额度={a.get('quota_used')}/{a.get('quota_limit')}"
                        for a in accs))
        r = c.get("/api/hub/accounts/qr/status", timeout=5)
        check("hub qr/status 200", r.status_code == 200, r.text[:200])
        r = c.get("/api/hub/tasks", timeout=5)
        check("hub tasks 200", r.status_code == 200, r.text[:200])
    except Exception as exc:  # noqa: BLE001
        skip("hub 代理", f"hub 未运行或不可达（{type(exc).__name__}）")

    print("\n== 7. 生成模型与任务 ==")
    r = c.get("/api/models")
    check("GET /api/models 200", r.status_code == 200, r.text[:300])
    models = r.json() if r.status_code == 200 else {}
    print(f"        可用通道：{list(models.keys()) if isinstance(models, dict) else models}")
    r = c.get("/api/tasks", params={"canvas_id": cid})
    check("GET /api/tasks 200", r.status_code == 200, r.text[:300])

    print("\n== 8. DeepSeek 账号 ==")
    r = c.get("/api/deepseek/accounts")
    check("deepseek accounts 200", r.status_code == 200, r.text[:300])

    print("\n== 9. 静态首页 ==")
    r = c.get("/")
    check("GET / 200", r.status_code == 200, r.text[:200])
    check("首页是 HTML", "text/html" in r.headers.get("content-type", ""),
          str(r.headers.get("content-type")))
    check("首页引用构建产物", "/assets/" in r.text, r.text[:300])

    print("\n== 10. 清理测试画布 ==")
    r = c.delete(f"/api/canvases/{cid}")
    check("删除画布 200", r.status_code == 200, r.text[:200])
    r = c.get("/api/canvases")
    check("画布已移除",
          r.status_code == 200 and not any(x["id"] == cid for x in r.json()["canvases"]),
          r.text[:200])

    print("\n" + "=" * 56)
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项，跳过 {len(SKIP)} 项")
    if FAIL:
        print("\n失败明细：")
        for f in FAIL:
            print("  - " + f)
    if SKIP:
        print("\n跳过明细：")
        for s_ in SKIP:
            print("  - " + s_)
    print("=" * 56)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
