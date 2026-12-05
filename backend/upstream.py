# -*- coding: utf-8 -*-
"""统一的上游调用层：**限流整形 + 429/5xx 重试 + 并发闸门**。

## 为什么要有它

改造前 `backend/` 里有 22 处直接 `httpx.AsyncClient().post(...)` 的上游调用，
撞到限流时的行为是「打印一句提示 → 直接抛给用户」。实测后果：
一次生图撞 429，用户就直接看到失败，没有任何自动恢复。

## 对外接口（只有四个）

```python
await call(url, *, cfg, json=None, headers=None, timeout=180) -> (status, data, headers)
async for ev in stream(url, *, cfg, json=None, headers=None, timeout=180, on_first_token=None)
quota(key) -> dict          # 限流状态：并发、冷却剩余、下次可发时刻
stats() -> dict             # 全局统计，给设置页看
```

## 三条铁律（都是踩过的）

**① 429 有两个来源，两处都要查**
`httpx` 在网络层失败时会把响应包进异常：
`exc.response.status_code`；而我们自己 raise 的 `HTTPStatusError` 也有
`exc.response.status_code`。但如果直接看返回的 `Response.status_code`，
流式场景下又可能是 `None`。**只查一处必漏。**

**② `Retry-After` 优先于自定退避**
服务商明确告诉你等多久就别猜。它有两种形态：**秒数** 和 **HTTP 日期**
（`Wed, 21 Oct 2026 07:28:00 GMT`）—— 两种都要能解析。

**③ 流式只能在「还没吐出第一个字」时重试**
一旦吐了字再重发，用户会看到两份内容 —— 那比失败更糟。
所以 `on_first_token` 回调之后一律不再重试，直接把错误抛给上层。
"""
from __future__ import annotations

import asyncio
import email.utils
import json as _json
import random
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Callable, Optional

import httpx

# ── 默认参数（可按需在调用的 cfg 里覆盖）──────────────────────────────
DEFAULT_RPM = 60                  # 每分钟请求数；换算成「匀速间隔」= 60/rpm 秒
DEFAULT_MAX_CONCURRENT = 4        # 同一模型同时在飞的请求上限
def _is_connect_stage(exc: object) -> bool:
    """是不是「连接根本没建立起来」（= 请求一定没送达，重试安全）。

    复用 `hub/net.py` 的判据，避免两边各写一套。
    """
    try:
        from .hub.net import is_connect_stage_error
        return is_connect_stage_error(exc)
    except Exception:  # noqa: BLE001
        return False


DEFAULT_MAX_RETRY = 3             # 429/5xx 的重试次数上限
DEFAULT_BASE_DELAY = 0.8          # 退避基数（秒）
DEFAULT_MAX_DELAY = 20.0          # 退避上限（秒）
DEFAULT_QUEUE_WAIT = 30.0         # 排队最久等这么久，还轮不到就抛 QueueTimeout
# 连续失败多少次后把并发闸门收窄（服务出问题时少压它）
CONCURRENCY_SHRINK_AT = 5
CONCURRENCY_SHRINK_TO = 2


class QueueTimeout(RuntimeError):
    """排队超时 —— 上一个请求迟迟不回来、轮不到这个。"""


class StreamTruncated(RuntimeError):
    """流式响应中途断开（没收到 `data: [DONE]` 就结束了）。

    **不是限流、也不重试**：已经往用户那边吐过内容了，重发会变成两份。
    抛出来是为了让上层能给用户一句「回答被中断」，而不是假装答完了。
    """


@dataclass
class Limiter:
    """单个模型（按 base_url + model 名）的限流状态。

    状态存在**进程内存**里 —— 刻意不落盘：限流是短时状态，落盘会带来
    「重启后拿到过期冷却」这类更糟的问题。
    """
    key: str
    rpm: int = DEFAULT_RPM
    max_concurrent: int = DEFAULT_MAX_CONCURRENT
    next_ok_at: float = 0.0         # 下次可以发出的时刻（匀速整形）
    cooldown_until: float = 0.0     # 撞到 429 后的冷却截止
    inflight: int = 0
    queue_depth: int = 0
    throttle_events: int = 0        # 累计 429 次数
    recent_errors: int = 0          # 连续失败数（用于收窄并发）
    _sem: asyncio.Semaphore = field(default=None, repr=False)  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self._sem is None:
            self._sem = asyncio.Semaphore(self.max_concurrent)

    @property
    def interval(self) -> float:
        """匀速间隔：rpm=60 → 每秒最多发 1 个。"""
        return 60.0 / max(1, self.rpm)

    def shrink_if_degraded(self) -> None:
        """连续失败多 → 把并发收窄，少压上游（服务不健康时很有用）。"""
        if self.recent_errors >= CONCURRENCY_SHRINK_AT and self.max_concurrent > CONCURRENCY_SHRINK_TO:
            self.max_concurrent = CONCURRENCY_SHRINK_TO
            self._sem = asyncio.Semaphore(CONCURRENCY_SHRINK_TO)
            self.recent_errors = 0

    def snapshot(self) -> dict:
        now = time.time()
        return {
            "key": self.key,
            "inflight": self.inflight,
            "queue_depth": self.queue_depth,
            "max_concurrent": self.max_concurrent,
            "rpm": self.rpm,
            "cooldown_remaining": round(max(0.0, self.cooldown_until - now), 1),
            "next_send_in": round(max(0.0, self.next_ok_at - now), 1),
            "throttle_events": self.throttle_events,
        }


_LIMITERS: dict[str, Limiter] = {}


def _limiter_for(key: str, cfg: dict | None = None) -> Limiter:
    """取（必要时建）某个 key 的 limiter。

    ⚠️ 每次都要用 cfg 里的 rpm / max_concurrent **校准**已存在的 limiter：
    用户在设置里改了限流参数，若只在首次创建时读，之后改配置**完全不会生效**
    （曾因此把 rpm=100000 仍当 1 秒/次，测并发闸门时峰值被压成 1，
    误以为闸门太紧）。
    """
    lm = _LIMITERS.get(key)
    if lm is None:
        lm = Limiter(key=key)
        _LIMITERS[key] = lm
    if cfg:
        want_rpm = int(cfg.get("rpm", lm.rpm))
        want_conc = int(cfg.get("max_concurrent", lm.max_concurrent))
        if want_rpm != lm.rpm:
            lm.rpm = max(1, want_rpm)
        # 并发数变小才立刻收紧（换一个新的 Semaphore 是有代价的：
        # 老请求持有的许可会丢，所以只在**收紧**时重建，放宽则等下一个请求重建）
        if want_conc < lm.max_concurrent or lm._sem is None:
            lm.max_concurrent = max(1, want_conc)
            lm._sem = asyncio.Semaphore(lm.max_concurrent)
        elif want_conc > lm.max_concurrent:
            lm.max_concurrent = want_conc
    return lm


def quota(key: str) -> dict:
    """查某个 key 的限流状态。"""
    return _limiter_for(key).snapshot()


def stats() -> dict:
    """全部 limiter 的状态汇总。"""
    return {"limiters": [lm.snapshot() for lm in _LIMITERS.values()],
            "total": len(_LIMITERS)}


def reset_all() -> None:
    """清空所有限流状态（设置页的「重置限流状态」按钮用）。"""
    _LIMITERS.clear()


# ── 429 识别与退避计算 ────────────────────────────────────────────────

def _status_of(exc: BaseException) -> Optional[int]:
    """从异常里取状态码。**httpx 把响应包在 exc.response 里**，只看返回值会漏。"""
    resp = getattr(exc, "response", None)
    if resp is not None:
        code = getattr(resp, "status_code", None)
        if isinstance(code, int):
            return code
    code = getattr(exc, "status_code", None)
    return code if isinstance(code, int) else None


def parse_retry_after(value: Optional[str]) -> Optional[float]:
    """解析 `Retry-After`：**秒数** 或 **HTTP 日期**，两种都支持。

    服务商给的是什么就给什么，不要自作聪明改写 —— 猜错会让重试更频繁。
    """
    if not value:
        return None
    v = value.strip()
    try:
        return max(0.0, float(v))
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(v)
        if dt is None:
            return None
        import datetime as _dt
        now = _dt.datetime.now(_dt.timezone.utc)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_dt.timezone.utc)
        return max(0.0, (dt - now).total_seconds())
    except Exception:
        return None


def _backoff(attempt: int, base: float, cap: float) -> float:
    """指数退避 + 抖动。抖动是必要的：否则多个请求会同一时刻一起重试再一起撞。"""
    raw = min(base * (2 ** attempt), cap)
    return raw * (0.7 + 0.6 * random.random())


def _error_detail(resp: Any) -> str:
    """从错误响应里挖出有用的信息（各家结构不一样，尽力而为）。"""
    try:
        txt = resp.text or ""
    except Exception:
        return ""
    if not txt:
        return ""
    try:
        d = _json.loads(txt)
    except Exception:
        return txt[:300]
    if isinstance(d, dict):
        err = d.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err.get("type") or txt)[:300]
        if isinstance(err, str):
            return err[:300]
        for k in ("message", "detail", "msg"):
            if isinstance(d.get(k), str):
                return d[k][:300]
    return txt[:300]


# ── 限流闸门 ──────────────────────────────────────────────────────────

async def _acquire(lm: Limiter, queue_wait: float) -> None:
    """排队等许可：先等冷却结束、再等匀速时刻、最后抢并发闸门。

    每一步都有上限 —— 等不到就抛 `QueueTimeout`，不能让请求无限期挂着。
    """
    deadline = time.time() + queue_wait
    lm.queue_depth += 1
    try:
        # ① 冷却期
        while True:
            left = lm.cooldown_until - time.time()
            if left <= 0 or time.time() > deadline:
                break
            await asyncio.sleep(min(left, 0.25))
        # ② 匀速整形
        while True:
            now = time.time()
            gap = lm.next_ok_at - now
            if gap <= 0 or now > deadline:
                break
            await asyncio.sleep(min(gap, 0.25))
        # ③ 并发闸门
        try:
            await asyncio.wait_for(lm._sem.acquire(), timeout=max(0.05, deadline - time.time()))
        except asyncio.TimeoutError:
            raise QueueTimeout(
                f"排队超过 {queue_wait:.0f}s 还没轮到这个请求（并发上限 {lm.max_concurrent}，"
                f"队列里还有 {lm.queue_depth} 个）") from None
        # 等到了就把 next_ok_at 往前推
        lm.next_ok_at = max(lm.next_ok_at, time.time()) + lm.interval
        lm.inflight += 1
    finally:
        lm.queue_depth = max(0, lm.queue_depth - 1)


def _release(lm: Limiter) -> None:
    lm.inflight = max(0, lm.inflight - 1)
    try:
        lm._sem.release()
    except ValueError:
        pass


def _apply_throttle(lm: Limiter, resp: Any, attempt: int, cfg: dict) -> float:
    """撞了限流 → 记冷却、返回这次要等的秒数。

    `Retry-After` 优先；没有就指数退避（带抖动）。
    """
    lm.throttle_events += 1
    header = None
    try:
        header = resp.headers.get("Retry-After")
    except Exception:
        header = None
    wait = parse_retry_after(header)
    if wait is None:
        wait = _backoff(attempt,
                        float(cfg.get("base_delay", DEFAULT_BASE_DELAY)),
                        float(cfg.get("max_delay", DEFAULT_MAX_DELAY)))
    lm.cooldown_until = max(lm.cooldown_until, time.time() + wait)
    return wait


# ── 客户端 ────────────────────────────────────────────────────────────

def _client_for(cfg: dict, timeout: float) -> httpx.AsyncClient:
    """按配置建客户端。`use_env_proxy` 与既有代码保持一致（默认不用环境代理）。"""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=30),
        follow_redirects=True,
        trust_env=bool(cfg.get("use_env_proxy")),
    )


def _key_of(cfg: dict, url: str) -> str:
    """限流维度 = base_url + model（同一家不同模型额度是分开的）。"""
    base = (cfg.get("base_url") or "").rstrip("/")
    return f"{base}#{cfg.get('model') or url}"


async def call(url: str, *, cfg: dict, json: Any = None, data: Any = None,
               headers: dict | None = None, timeout: float = 180.0,
               method: str = "POST",
               # 分阶段超时：有的上游「连接很快、读取很慢」（返回 200 后慢慢吐 3MB b64），
               # 单一 timeout 会把 read 也卡死。生图/视频调用点要用它。
               timeouts: Any = None,
               files: Any = None,
               # 返回二进制（音频/文件下载）时置 False，否则按 JSON 解析。
               # ⚠️ TTS 返回的是 mp3/wav 字节流，当 JSON 解会抛「Expecting value」，
               #    报出来的错完全指不到真因。
               parse_json: bool = True,
               # ⚠️⚠️ **这个请求幂等吗**（用户 2026-10-23）：
               #   付费生成接口（生图/生视频）**不是幂等**的 ——
               #   每发一次都可能扣一次费。对它们传 idempotent=False：
               #     · 5xx **不重试**（上游可能已经生成完并计费了）
               #     · 网络异常只重试「连接阶段」（请求确定没送达），
               #       「已发出但读响应失败」绝不重试
               #   chat/embedding/读模型清单这类幂等调用保持默认 True。
               idempotent: bool = True) -> tuple[int, Any, dict]:
    """带限流与重试的一次性调用。

    返回 `(status, data, headers)`：
      · `status` 200 且 `data` 是已解析的 JSON（或 bytes/文本）→ 成功
      · 重试耗尽仍失败 → **把最后一次的响应原样返回**（不抛异常），
        让调用方沿用它自己那套错误文案与 hint 逻辑 —— 不要在这里
        另起一套错误体系，否则各调用点的提示会互相打架。
    真的连不上（网络异常、重试全失败）才抛异常。

    `files` 走 multipart（图生图 `/images/edits` 用）。⚠️ 带 `files` 时**不能同时
    带 `json`** —— httpx 会报错；`data` 则是 multipart 的普通字段。
    """
    lm = _limiter_for(_key_of(cfg, url), cfg)
    max_retry = int(cfg.get("max_retry", DEFAULT_MAX_RETRY))
    queue_wait = float(cfg.get("queue_wait", DEFAULT_QUEUE_WAIT))
    last_resp = None

    def _mk() -> httpx.AsyncClient:
        if timeouts is not None:
            return httpx.AsyncClient(timeout=timeouts, follow_redirects=True,
                                    trust_env=bool(cfg.get("use_env_proxy")))
        return _client_for(cfg, timeout)

    for attempt in range(max_retry + 1):
        await _acquire(lm, queue_wait)
        try:
            async with _mk() as client:
                kw: dict = {"headers": headers or {}}
                if files is not None:
                    kw["data"] = data
                    kw["files"] = files
                elif data is not None:
                    kw["data"] = data
                else:
                    kw["json"] = json
                r = await client.request(method, url, **kw)
        except Exception as exc:
            lm.recent_errors += 1
            lm.shrink_if_degraded()
            _release(lm)
            # 网络层错误。
            # ⚠️ 非幂等请求（付费生成）只在「连接阶段」失败时重试：
            #    `ServerDisconnectedError` / 读超时 说明请求**已经发出去了**，
            #    重试会把同一次生成再发一遍 → 重复扣费。
            if not idempotent and not _is_connect_stage(exc):
                raise
            if attempt >= max_retry:
                raise
            await asyncio.sleep(_backoff(
                attempt,
                float(cfg.get("base_delay", DEFAULT_BASE_DELAY)),
                float(cfg.get("max_delay", DEFAULT_MAX_DELAY))))
            continue

        try:
            if r.status_code == 429:
                _apply_throttle(lm, r, attempt, cfg)
                lm.recent_errors += 1
                # ⚠️ 这里原来漏了 shrink_if_degraded()，只有 5xx 分支有 ——
                # 结果「一直在被限流」恰恰**不会**触发收窄，而那正是最该
                # 少压上游的场景（并发降下来才有机会让对方把积压消化掉）。
                lm.shrink_if_degraded()
                if attempt >= max_retry:
                    return r.status_code, _error_detail(r), dict(r.headers)
                # 冷却已由 _apply_throttle 设好，_acquire 会等它
                continue
            if r.status_code >= 500:
                lm.recent_errors += 1
                lm.shrink_if_degraded()
                # ⚠️ 非幂等（付费生成）：5xx 不重试 —— 上游可能已经生成完并计费，
                #    再发一次就是重复扣费。直接把这次响应交回调用方报错。
                if not idempotent or attempt >= max_retry:
                    return r.status_code, _error_detail(r), dict(r.headers)
                await asyncio.sleep(_backoff(
                    attempt,
                    float(cfg.get("base_delay", DEFAULT_BASE_DELAY)),
                    float(cfg.get("max_delay", DEFAULT_MAX_DELAY))))
                continue
            # 成功或 4xx（4xx 重试没意义，直接交回给调用方判断）
            lm.recent_errors = 0
            last_resp = r
            if not parse_json:
                payload: Any = r.content
            else:
                try:
                    payload = r.json()
                except Exception:
                    payload = r.text
            return r.status_code, payload, dict(r.headers)
        finally:
            _release(lm)

    # 理论上到不了这里；兜底防止返回 None
    if last_resp is not None:
        return last_resp.status_code, _error_detail(last_resp), dict(last_resp.headers)
    return 599, "重试耗尽且没有拿到任何响应", {}


async def stream(url: str, *, cfg: dict, json: Any = None, headers: dict | None = None,
                 timeout: float = 300.0, method: str = "POST",
                 on_line: Optional[Callable[[str], Any]] = None,
                 on_first_token: Optional[Callable[[], None]] = None
                 ) -> AsyncIterator[tuple[int, str, Any]]:
    """带限流与重试的流式调用。

    产出 `(status, line, parsed)`：
      · 正常 → `(200, "data: {...}", 解析后的 dict)`
      · 上游直接报错（非 2xx）→ `(status, 错误文本, None)`，**不重试**
        （状态码已经告诉我们原因了，等退避也等不来 200）

    ## ⚠️ 重试边界
    一旦 `on_first_token()` 被调用（= 已经往用户那边吐过东西了），
    **后面任何失败都不再重试**，直接把异常抛出去。理由见文件头铁律③。
    """
    lm = _limiter_for(_key_of(cfg, url), cfg)
    max_retry = int(cfg.get("max_retry", DEFAULT_MAX_RETRY))
    queue_wait = float(cfg.get("queue_wait", DEFAULT_QUEUE_WAIT))
    started = False            # 是否已经吐出过内容

    def _mark_started() -> None:
        nonlocal started
        if not started:
            started = True
            if on_first_token:
                on_first_token()

    for attempt in range(max_retry + 1):
        await _acquire(lm, queue_wait)
        try:
            async with _client_for(cfg, timeout) as client:
                async with client.stream(method=method, url=url, json=json,
                                         headers=headers or {}) as r:
                    if r.status_code >= 400:
                        body = (await r.aread()).decode("utf-8", "replace")
                        # 非 2xx 直接交给上层判断，**不重试**：
                        # 状态码已经说明这个请求本身不对，等退避也等不来 200。
                        # 429 例外：仍然要记冷却，否则接下来每个请求都会去撞同一堵墙。
                        if r.status_code == 429:
                            _apply_throttle(lm, r, attempt, cfg)
                        yield r.status_code, body[:400], None
                        return
                    saw_done = False
                    async for raw in r.aiter_lines():
                        if not raw:
                            continue
                        _mark_started()
                        line = raw.strip()
                        if line == "data: [DONE]":
                            # ⚠️ `[DONE]` 是**协议结束标记、不是内容**，
                            # 必须**不产出**（`payload=None`）。
                            # 产出的话上层会用「payload 为 None」判断
                            # 「这是错误响应体」，于是把 `[DONE]` 当成错误文本
                            # 抛给用户 —— 实测症状：正常回答完却报
                            # 「返回 HTTP 200：data: [DONE]」。
                            saw_done = True
                            continue
                        if on_line:
                            await _maybe_await(on_line, line)
                        payload = None
                        if line.startswith("data:"):
                            body = line[5:].strip()
                            if body:
                                try:
                                    payload = _json.loads(body)
                                except Exception:
                                    payload = None
                        yield r.status_code, line, payload
                    # ⚠️ httpx 把「流中途断链」当**正常结束**处理，
                    # `aiter_lines()` 直接迭代完毕、**不抛异常** ——
                    # 实测上游吐了半个字就断链，客户端这边毫无察觉，
                    # 于是上层以为回答完了，用户看到的是半截内容加一个正常结束。
                    # 所以自己判：SSE 正常结束必须有 `data: [DONE]`，
                    # 没见到就说明是**中途断了**，必须告诉上层（上层据此提示用户）。
                    if started and not saw_done:
                        lm.recent_errors += 1
                        lm.shrink_if_degraded()
                        raise StreamTruncated(
                            f"上游在返回完成标记前中断了连接"
                            f"（已收到部分内容，不自动重试以免内容重复）")
                    lm.recent_errors = 0
                    return
        except Exception as exc:
            if started:
                # 已经吐过字了 —— 重发会让用户看到两份内容
                raise
            if attempt >= max_retry:
                raise
            await asyncio.sleep(_backoff(
                attempt,
                float(cfg.get("base_delay", DEFAULT_BASE_DELAY)),
                float(cfg.get("max_delay", DEFAULT_MAX_DELAY))))
        finally:
            _release(lm)


async def _maybe_await(fn: Callable[[str], Any], arg: str) -> None:
    r = fn(arg)
    if asyncio.iscoroutine(r):
        await r
