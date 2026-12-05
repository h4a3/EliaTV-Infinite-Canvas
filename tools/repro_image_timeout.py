# -*- coding: utf-8 -*-
"""复现后端侧的超时：直接调 generate_image（与路由完全同一条路径）。

对照实验：连续调两次，看是不是第一次慢、第二次快。
如果第一次也慢 → 与 uvicorn 无关，是这个模型/这个 key 偶发。
如果第一次慢第二次快 → 连接复用/预热问题。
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
    print("模型:", cfg["model"], "base:", cfg["base_url"])

    for i in (1, 2):
        t0 = time.time()
        try:
            b = await cm.generate_image(cfg, "一只橘猫坐在窗台上看夕阳", "1:1", None, timeout=300)
            print(f"第{i}次:成功 {len(b)} 字节，耗时 {time.time()-t0:.1f}s")
        except Exception as e:
            print(f"第{i}次:失败 {type(e).__name__}: {str(e)[:160]}，耗时 {time.time()-t0:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())