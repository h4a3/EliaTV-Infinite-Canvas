"""诊断：绕过 hub 的重试逻辑，只调一次 generate_image，看是否还会限流。

如果单次成功 → 证明 710022002 是 hub 的重试风暴自己造成的。
如果单次也失败 → 问题在 session / 底层调用方式。
"""

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(r"E:\doudoudoubao")
# 包实际在 doubao2api/ 子目录下（hub 也是这么挂 sys.path 的）
sys.path.insert(0, str(ROOT / "doubao2api"))

from doubao2api.client import DoubaoChatClient  # noqa: E402


async def main():
    acc = "acc01"
    sess = ROOT / "accounts" / acc / ".doubao_session.json"
    print(f"账号: {acc}")
    print(f"session: {sess}  存在={sess.exists()}")
    if not sess.exists():
        print("session 不存在，退出")
        return

    t0 = time.time()
    try:
        async with DoubaoChatClient.from_session(
            session_file=str(sess), timeout_seconds=180
        ) as client:
            print("客户端已建立，开始单次生图（不重试）…")
            result = await client.generate_image(
                prompt="一只橘猫坐在窗台上看夕阳，写实风格",
                ratio="1:1",
            )
        dt = time.time() - t0
        imgs = getattr(result, "images", None) or []
        print(f"✅ 单次生图成功  耗时={dt:.1f}s  图片数={len(imgs)}")
        if imgs:
            im = imgs[0]
            url = (getattr(im, "ori_raw_url", "") or getattr(im, "ori_url", "")
                   or getattr(im, "raw_url", "") or getattr(im, "thumb_url", ""))
            print(f"   图片URL: {url[:110]}")
    except Exception as exc:  # noqa: BLE001
        dt = time.time() - t0
        print(f"❌ 单次生图失败  耗时={dt:.1f}s")
        print(f"   错误: {str(exc)[:300]}")


asyncio.run(main())