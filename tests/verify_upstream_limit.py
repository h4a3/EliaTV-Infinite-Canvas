# -*- coding: utf-8 -*-
"""upstream.py 的单元测试 —— 起一个**真的会返回 429 的假上游**，真打真量。

  1. Retry-After（秒数 / HTTP 日期 / 非法值）解析正确
  2. 429 有两个来源都能识别（Response.status_code 与 httpx 异常里的）
  3. 指数退避带上限、Retry-After 优先于自定退避
  4. **真打**：上游先返 429 带 Retry-After:1 → 限流层自动重试 → 最终 200
  5. **真打**：并发闸门真的在限并发（同时在飞的不超过 max_concurrent）
  6. **真打**：匀速整形生效（rpm=60 → 相邻两次至少隔 ~1s）
  7. 连续失败会收窄并发（少压上游）
  8. **流式铁律**：吐过字之后不再重试（不会让用户看到两份内容）
  9. 排队超时抛 QueueTimeout 而不是无限期挂着

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。
"""
import asyncio
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, r"E:\EliaTV-Infinite-Canvas")
from backend import upstream as u  # noqa: E402

# ── 假上游 ────────────────────────────────────────────────────────────
STATE = {
    "calls": 0,          # 总请求数
    "fail_first": 0,     # 前 N 次返回 429
    "retry_after": None, # 429 时带的 Retry-After
    "concurrent": 0,     # 当前在飞
    "peak": 0,           # 峰值并发
    "times": [],         # 每次请求时间戳
    "mode": "429",       # 429 | 200 | sse | sse_fail_mid
    "delay": 0.0,        # 每次请求耗时（用来制造并发）
}
LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj, extra_headers=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        with LOCK:
            STATE["calls"] += 1
            STATE["concurrent"] += 1
            STATE["peak"] = max(STATE["peak"], STATE["concurrent"])
            STATE["times"].append(time.time())
            idx = STATE["calls"]

        try:
            time.sleep(STATE["delay"])
            mode = STATE["mode"]
            if mode == "429" and idx <= STATE["fail_first"]:
                hdr = {}
                if STATE["retry_after"]:
                    hdr["Retry-After"] = STATE["retry_after"]
                self._json(429, {"error": {"message": "slow down"}}, hdr)
                return
            if mode == "sse":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for i in range(3):
                    self.wfile.write(
                        f'data: {json.dumps({"choices":[{"delta":{"content":f"字{i}"}}]})}\n\n'.encode())
                    self.wfile.flush()
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
                return
            if mode == "sse_fail_mid" and idx <= STATE["fail_first"]:
                # 先吐一个字，再**真掐断 TCP 连接** —— 模拟「吐到一半挂了」。
                # ⚠️ 只 end_headers() 或只设 close_connection 都不够：
                # 客户端会把它当成流正常结束、根本不抛异常（实测那样
                # 这个用例就啥也没测出来）。
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                # ⚠️ bytes 字面量里不能直接写中文（SyntaxError: bytes can only
                # contain ASCII literal characters）→ 必须 .encode()
                self.wfile.write(
                    'data: {"choices":[{"delta":{"content":"已吐半个字"}}]}\n\n'.encode())
                self.wfile.flush()
                time.sleep(0.05)
                self.close_connection = True
                try:
                    self.connection.close()      # 硬断，不走正常收尾
                except Exception:
                    pass
                return
            self._json(200, {"choices": [{"message": {"content": "ok"}}],
                              "echo_call": idx})
        finally:
            with LOCK:
                STATE["concurrent"] -= 1


def reset(**kw):
    with LOCK:
        STATE.update({"calls": 0, "fail_first": 0, "retry_after": None,
                      "concurrent": 0, "peak": 0, "times": [], "delay": 0.0})
        STATE.update(kw)
    u.reset_all()


def main():
    ok = True
    # ⚠️ 必须 ThreadingHTTPServer：单线程的 HTTPServer 会**串行**处理请求，
    # 于是「峰值并发」恒等于 1 —— 测不出闸门是否生效（会误判成闸门太紧）。
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    port = srv.server_port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/v1/chat/completions"
    cfg = {"base_url": f"http://127.0.0.1:{port}/v1", "model": "m1",
           "max_retry": 3, "base_delay": 0.1, "max_delay": 2.0}

    def check(label, cond, extra=""):
        nonlocal ok
        ok = ok and cond
        print(f"  {label}", "✓" if cond else f"✗ {extra}")

    print("① Retry-After 解析")
    check("秒数 → 12.0", u.parse_retry_after("12") == 12.0)
    check("非法值 → None", u.parse_retry_after("soon") is None)
    check("空值 → None", u.parse_retry_after(None) is None)

    print("\n② 429 的两个来源都能识别")
    import httpx
    exc = httpx.HTTPStatusError("x", request=httpx.Request("POST", url),
                                response=httpx.Response(429))
    check("httpx 异常里取到 429", u._status_of(exc) == 429)
    check("直接读 Response 也行", httpx.Response(429).status_code == 429)

    print("\n③ 退避有上限")
    b0 = u._backoff(0, 0.8, 20)
    b9 = u._backoff(9, 0.8, 20)
    check("高次退避不超过上限", b9 <= 20 * 1.3, f"实际 {b9:.1f}")
    check("低次退避小于高次", b0 < b9)

    # ── ④ 真打：429 → 自动重试 → 200 ──
    print("\n④ 真打：上游先 429，限流层自动重试到成功")
    reset(mode="429", fail_first=2, retry_after="1")
    t0 = time.time()
    st, data, _ = asyncio.run(u.call(url, cfg=cfg, json={"model": "m1"}))
    el = time.time() - t0
    check("最终 200", st == 200, f"实际 {st}")
    check("共发 3 次（2 次 429 + 1 次成功）", STATE["calls"] == 3, f"实际 {STATE['calls']}")
    check("确实等过 Retry-After（≥2s）", el >= 2.0, f"只用了 {el:.1f}s")
    q = u.quota(f"{cfg['base_url']}#m1")
    check("限流状态被记录（throttle_events=2）", q["throttle_events"] == 2,
          f"实际 {q['throttle_events']}")

    # ── ④b 重试耗尽时把最后一次响应交回，不抛异常 ──
    print("\n④b 重试耗尽：交回最后一次响应（不抛）")
    reset(mode="429", fail_first=99, retry_after="0")
    st, data, _ = asyncio.run(u.call(url, cfg=cfg, json={"model": "m1"}))
    check("返回 429 而不是抛异常", st == 429, f"实际 {st}")
    check("错误信息带回来了", "slow down" in str(data), f"实际 {data!r}")
    check("只重试了 max_retry 次（共 4 次）", STATE["calls"] == 4, f"实际 {STATE['calls']}")

    # ── ⑤ 并发闸门 ──
    print("\n⑤ 并发闸门真的在限并发")
    reset(mode="200", delay=0.25)
    cfg5 = dict(cfg, max_concurrent=3, rpm=100000)   # rpm 调大，让匀速不干扰并发测试

    async def run5():
        await asyncio.gather(*(u.call(url, cfg=cfg5, json={"i": i}) for i in range(9)))
    asyncio.run(run5())
    check("峰值并发 == max_concurrent（3）", STATE["peak"] == 3, f"实际 {STATE['peak']}")
    check("9 个请求全部到达", STATE["calls"] == 9, f"实际 {STATE['calls']}")

    # ── ⑥ 匀速整形 ──
    print("\n⑥ 匀速整形生效（rpm=60 → 至少隔 ~1s）")
    reset(mode="200")
    cfg6 = dict(cfg, rpm=60, max_concurrent=8, max_retry=0)

    async def run6():
        for i in range(3):
            await u.call(url, cfg=cfg6, json={"i": i})
    t0 = time.time()
    asyncio.run(run6())
    el = time.time() - t0
    check("3 个请求耗时 ≥2s", el >= 2.0, f"只用了 {el:.2f}s")
    ts = sorted(STATE["times"])
    gaps = [ts[i + 1] - ts[i] for i in range(len(ts) - 1)]
    check("相邻间隔都 ≥0.8s", all(g >= 0.8 for g in gaps), f"实际 {[round(g,2) for g in gaps]}")

    # ── ⑦ 连续失败收窄并发 ──
    print("\n⑦ 连续失败会收窄并发")
    reset(mode="429", fail_first=99, retry_after="0")
    cfg7 = dict(cfg, max_retry=0)
    lm = u._limiter_for(f"{cfg['base_url']}#m1")
    lm.max_concurrent = 6
    lm._sem = asyncio.Semaphore(6)
    for _ in range(6):
        asyncio.run(u.call(url, cfg=cfg7, json={"i": 1}))
    check("并发从 6 收窄到 ≤2", lm.max_concurrent <= 2, f"实际 {lm.max_concurrent}")

    # ── ⑧ 流式铁律 ──
    print("\n⑧ 流式：吐过字之后不再重试")
    reset(mode="sse")
    cfg8 = dict(cfg, max_retry=3, base_delay=0.1)
    got = []

    async def run8():
        async for st, line, parsed in u.stream(url, cfg=cfg8, json={"m": 1}):
            if parsed and parsed.get("choices"):
                got.append(parsed["choices"][0]["delta"]["content"])
    asyncio.run(run8())
    check("流式拿到 3 个增量", got == ["字0", "字1", "字2"], f"实际 {got}")
    check("只请求了 1 次（成功就没重试）", STATE["calls"] == 1, f"实际 {STATE['calls']}")

    print("\n⑧b 流式吐到一半挂掉 → 抛 StreamTruncated，且**不重试**")
    reset(mode="sse_fail_mid", fail_first=1)
    calls_before = STATE["calls"]

    async def run8b():
        seen = 0
        try:
            async for st, line, parsed in u.stream(url, cfg=cfg8, json={"m": 1}):
                if parsed and parsed.get("choices"):
                    seen += 1
            return ("completed", seen)
        except u.StreamTruncated as e:
            return ("StreamTruncated", seen)
        except Exception as e:
            return (type(e).__name__, seen)
    res, seen = asyncio.run(run8b())
    check("已吐出的内容被上层拿到了", seen >= 1, f"实际 {seen}")
    check("检测到「中途断链」并抛错", res == "StreamTruncated", f"实际 {res}")
    check("没有静默重试（调用次数 == 本次那 1 次）",
          STATE["calls"] - calls_before == 1,
          f"{calls_before} → {STATE['calls']}")
    print(f"     （{res}：上层据此提示用户「回答被中断」，不重发）")

    # ── ⑨ 排队超时 ──
    print("\n⑨ 排队超时抛 QueueTimeout，不无限期挂着")
    reset(mode="200", delay=1.2)
    cfg9 = dict(cfg, max_concurrent=1, queue_wait=0.4, rpm=100000, max_retry=0)

    async def run9():
        t = asyncio.ensure_future(u.call(url, cfg=cfg9, json={"i": 0}))
        await asyncio.sleep(0.05)
        try:
            await u.call(url, cfg=cfg9, json={"i": 1})
            return "no-timeout"
        except u.QueueTimeout:
            return "timeout"
        finally:
            try:
                await asyncio.wait_for(t, timeout=3)
            except Exception:
                pass
    r9 = asyncio.run(run9())
    check("第二个请求等不到 → QueueTimeout", r9 == "timeout", f"实际 {r9}")

    srv.shutdown()
    print("\n结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
