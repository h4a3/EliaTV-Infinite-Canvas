# -*- coding: utf-8 -*-
"""协议插件 → 真实上游调用（验证端到端可用）。

    .venv/Scripts/python.exe -m backend.probe_plugin_live
"""
from __future__ import annotations

import asyncio
import base64
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx                                # noqa: E402

from backend import custom_models as cm     # noqa: E402
from backend import db                      # noqa: E402
from backend import protocol_plugins as pp  # noqa: E402

_IMAGE_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"RIFF")


async def main():
    db.init()
    cfg = next((m for m in cm.list_models()
                if m.get("model") == "agnes-image-2.5-flash"), None)
    if not cfg:
        print("库里没有 agnes-image-2.5-flash，先在设置里导入")
        return
    if not cfg.get("api_key"):
        print("该模型没有 API Key")
        return

    manifest = pp.get("agnes-image")
    req = pp.build_request(manifest, {"apiKey": cfg["api_key"]}, {
        "model": cfg["model"],
        "prompt": "协议插件端到端验证：一只橘猫坐在窗台上",
        "aspectRatio": "1:1",
        "resolution": "1K",
        "images": [],
    })
    print("=== 由 manifest 构造出的请求 ===")
    print(f"{req['method']} {req['url']}")
    import json as _j
    print("body =", _j.dumps(req["json"], ensure_ascii=False))

    t0 = time.time()
    async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, read=90.0),
                                 follow_redirects=True, trust_env=False) as c:
        r = await c.request(req["method"], req["url"],
                            headers=req["headers"], json=req.get("json"))
    el = time.time() - t0
    print(f"\n=== 上游响应 HTTP {r.status_code} · {el:.1f}s · {len(r.content)} 字节 ===")

    try:
        out = pp.parse_response(manifest, r.json())
    except pp.ProtocolError as e:
        print("❌ manifest 判定为失败：", e)
        print("原始：", r.text[:300])
        return

    imgs = out.get("images") or []
    print(f"manifest 解析出 {len(imgs)} 张图")
    if not imgs:
        print("❌ 没解析到图片，原始：", r.text[:300])
        return

    first = imgs[0]
    if first.get("url"):
        print("url =", first["url"][:100])
        async with httpx.AsyncClient(timeout=90, follow_redirects=True,
                                     trust_env=False) as c2:
            img = await c2.get(first["url"])
        data = img.content
        print(f"下载 {len(data)} 字节 · 是图片: {any(data.startswith(m) for m in _IMAGE_MAGIC)}")
    else:
        b64 = (first.get("dataUrl") or "").split(",", 1)[-1]
        data = base64.b64decode(b64)
        print(f"dataUrl 解码 {len(data)} 字节 · 是图片: {any(data.startswith(m) for m in _IMAGE_MAGIC)}")

    print("\n" + ("✅ 协议插件端到端可用：manifest 构造请求 → 上游 → 解析 → 拿到真图"
                    if data[:4] == b"\x89PNG" or data[:3] == b"\xff\xd8\xff" else "❌ 未拿到有效图片"))


if __name__ == "__main__":
    asyncio.run(main())