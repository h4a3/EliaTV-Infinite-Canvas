# -*- coding: utf-8 -*-
"""交付可靠性层自测。

    .venv/Scripts/python.exe -m backend.test_delivery
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import delivery as D  # noqa: E402

PASS, FAIL = 0, 0


def check(name, got, want):
    global PASS, FAIL
    if got == want:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name}\n      期望: {want!r}\n      实际: {got!r}")


def test_watchdog():
    print("\n[1] 空闲监视器（idle watchdog）")
    # 不喂 → 到期
    w = D._IdleWatchdog(0.25)
    time.sleep(0.05)
    check("未到期", w.expired, False)
    time.sleep(0.3)
    check("到期后置位", w.expired, True)
    check("置位后粘住（不会自愈）", w.expired, True)

    # 持续喂 → 永不到期（这正是 BeefTV idleResetReader 的意义：
    # 「慢但一直有进展」不该被误杀）
    w2 = D._IdleWatchdog(0.2)
    for _ in range(6):
        time.sleep(0.1)
        w2.feed()
    check("持续喂数据不判超时", w2.expired, False)
    print("     ↑ 关键：单次 read=300s 会误杀这种，idle 判定不会")


def test_paid_error():
    print("\n[2] 付费保护文案")
    check("下载失败文案含「不要立即重新提交」",
          "不要立即重新提交" in D.paid_error("download_failed"), True)
    check("提交不确定文案",
          D.paid_error("submit_uncertain").startswith("提交结果尚未确认"), True)
    check("停滞文案提示别重试（会重复计费）",
          "重复计费" in D.paid_error("stalled"), True)
    check("余额不足文案",
          D.paid_error("balance") == "账户余额不足，请去充值", True)
    check("带 detail 时拼接",
          D.paid_error("auth", "HTTP 401").endswith("（HTTP 401）"), True)


def test_progress():
    print("\n[3] 进度注册表")

    async def run():
        await D.clear_progress("t1:0")
        await D.record_progress("t1:0", 100, 1000)
        await D.record_progress("t1:0", 600, 1000)
        r = D.get_progress("t1")
        ok_shape = r is not None and len(r["outputs"]) == 1 \
            and r["outputs"][0]["downloadedBytes"] == 600 \
            and r["outputs"][0]["totalBytes"] == 1000 \
            and r["outputs"][0]["state"] == "downloading"
        check("进度可记录可读取", ok_shape, True)
        await D.clear_progress("t1:0")
        check("清除后返回 None", D.get_progress("t1"), None)
        # 未知任务
        check("未知任务返回 None", D.get_progress("nope"), None)

    asyncio.run(run())


def test_live():
    print("\n[4] 真实下载（本地HTTP 服务，验证 idle 逻辑不影响正常下载）")
    import http.server
    import threading

    BODY = b"\x89PNG" + b"x" * (300 * 1024)      # 300KB

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("content-type", "image/png")
            self.send_header("content-length", str(len(BODY)))
            self.end_headers()
            # 分 6 块、每块间隔 0.08s 发出 —— 模拟「慢但持续有进展」
            chunk = len(BODY) // 6
            for i in range(0, len(BODY), chunk):
                self.wfile.write(BODY[i:i + chunk])
                self.wfile.flush()
                time.sleep(0.08)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    async def run():
        seen: list[int] = []
        data = await D.fetch_bytes(
            f"http://127.0.0.1:{port}/x.png",
            idle_timeout=1.0, timeout=30,
            progress=lambda d, t: seen.append(d),
        )
        check("完整下载字节数一致", len(data), len(BODY))
        check("是 PNG 魔数", data[:4], b"\x89PNG")
        check("进度回调被调用", len(seen) > 0, True)

    asyncio.run(run())
    srv.shutdown()


def test_404():
    print("\n[5] 上游 4xx 不重试（避免无意义请求）")
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        hits = 0

        def do_GET(self):
            H.hits += 1
            self.send_response(404)
            self.send_header("content-length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    async def run():
        try:
            await D.fetch_bytes(f"http://127.0.0.1:{port}/missing", timeout=10)
            check("404 应抛错", "no-error", "error")
        except D.DeliveryError as e:
            check("404 抛DeliveryError", "404" in str(e), True)
        check("404 只请求一次（不重试）", H.hits, 1)

    asyncio.run(run())
    srv.shutdown()


def main():
    print("=" * 62)
    print("交付可靠性层自测")
    print("=" * 62)
    test_watchdog()
    test_paid_error()
    test_progress()
    test_live()
    test_404()
    print("\n" + "=" * 62)
    print(f"通过 {PASS} · 失败 {FAIL}")
    print("=" * 62)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())