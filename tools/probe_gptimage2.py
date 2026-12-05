# -*- coding: utf-8 -*-
"""直连中转站测 gpt-image-2 的真实耗时（绕开后端的300s 超时）。

回答两个问题：
  1. 上游到底要多久出图（是不是真的只是慢）
  2. 到底返回了什么（图片 url / b64_json / 报错）
"""
import asyncio
import sys
import time

sys.path.insert(0, r"E:\EliaTV-Infinite-Canvas")

from backend import custom_models as cm  # noqa: E402
from backend import db                   # noqa: E402


async def main():
    db.init()
    cfg = next((m for m in cm.list_models() if m.get("id") == "57372a1d6033"), None)
    if not cfg:
        print("找不到该模型"); return
    print("模型:", cfg["model"], " 地址:", cfg["base_url"])

    import httpx
    headers = {"Content-Type": "application/json",
               "Authorization": f"Bearer {cfg['api_key']}"}
    body = {"model": cfg["model"], "prompt": "一只橘猫坐在窗台上看夕阳",
            "size": "1024x1024", "n": 1}

    for timeout in (600,):
        t0 = time.time()
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True,
                                         trust_env=False) as c:
                r = await c.post(f"{cfg['base_url'].rstrip('/')}/images/generations",
                                 headers=headers, json=body)
                el = time.time() - t0
                print(f"耗时 {el:.1f}s  HTTP {r.status_code}")
                if r.status_code >= 400:
                    print("  错误原文:", r.text[:400])
                    continue
                data = r.json()
                d = (data.get("data") or [{}])[0]
                print("  返回字段:", list(d.keys()))
                if d.get("url"):
                    print("  url:", d["url"][:120])
                if d.get("b64_json"):
                    print(f"  b64 长度: {len(d['b64_json'])}")
                print("  usage:", data.get("usage"))
        except Exception as e:
            print(f"耗时 {time.time()-t0:.1f}s  异常 {type(e).__name__}: {str(e)[:200]}")


if __name__ == "__main__":
    asyncio.run(main())