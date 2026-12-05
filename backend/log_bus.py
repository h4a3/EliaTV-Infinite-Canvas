# -*- coding: utf-8 -*-
"""统一实时日志总线：聚合 DeepSeek / 豆包 hub / 系统事件，通过 SSE 推给前端。"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from typing import AsyncIterator

MAX_HISTORY = 1500   # 降噪之后不需要太大，但留足一次完整生成（4~6 分钟）的量

_history: deque[dict] = deque(maxlen=MAX_HISTORY)
_subscribers: set[asyncio.Queue] = set()


# hub 任务号 → 画布 id 的映射缓存（避免每条日志都查一次库）
_TASK_CANVAS: dict[str, str] = {}

# ⚠️ 用户 2026-10-21：「其他日志通用，视频日志不通用」——
#   只有 **视频日志**（豆包的参数确认清单）按画布隔离并落库；
#   豆包/系统/访问 这些**通用**日志不按画布过滤，也不入库。
_SCOPED_SOURCES = ("视频日志",)
# 需要落库（刷新/重启后还在）的类别 —— 目前只有视频日志
_PERSIST_SOURCES = ("视频日志",)

# 每个画布在内存里保留多少条（重启后从库里读回）
_PER_CANVAS_KEEP = 800


def _canvas_of_task(task_id: str) -> str:
    """hub 任务号 → 画布 id。查不到就返回空串（不阻塞日志）。"""
    if not task_id:
        return ""
    if task_id in _TASK_CANVAS:
        return _TASK_CANVAS[task_id]
    try:
        from .db import query_one
        row = query_one(
            "SELECT canvas_id FROM tasks WHERE provider_task_id=? ORDER BY rowid DESC LIMIT 1",
            (task_id,),
        )
        cid = (row or {}).get("canvas_id") or ""
    except Exception:  # noqa: BLE001
        cid = ""
    _TASK_CANVAS[task_id] = cid
    return cid


def _persist(entry: dict) -> None:
    """把「视频日志/豆包」落库，按画布可回放（用户 2026-10-21）。"""
    if entry.get("source") not in _PERSIST_SOURCES:
        return
    try:
        from .db import execute, now
        cid = entry.get("canvas_id") or _canvas_of_task(entry.get("task_id") or "")
        if not cid:
            return                      # 找不到归属画布就不入库，免得变成孤儿数据
        execute(
            "INSERT INTO task_logs(canvas_id, task_id, source, level, message, ts, created_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (cid, entry.get("task_id") or "", entry.get("source") or "",
             entry.get("level") or "info", entry.get("message") or "",
             entry.get("ts") or time.strftime("%H:%M:%S"), now()),
        )
        entry["canvas_id"] = cid
        # 内存里也按画布留一份，刷新页面时立刻能补出来
        _history.append(entry)
    except Exception:  # noqa: BLE001
        pass


def publish(source: str, level: str, message: str, **extra) -> dict:
    """发布一条日志。source 通常为 DeepSeek / 豆包 / 系统。"""
    entry = {
        "ts": time.strftime("%H:%M:%S"),
        "source": source,
        "level": level,
        "message": message,
        **extra,
    }
    # 需要留档的（视频日志）：补画布归属 + 落库（_persist 内部自己 append 到 _history）
    if source in _PERSIST_SOURCES:
        _persist(entry)
        # 找不到归属画布时 _persist 不会 append —— 这里补上，
        # 否则这条会「实时能看到、但刷新后就没了」
        if not entry.get("canvas_id"):
            _history.append(entry)
    else:
        _history.append(entry)
    for q in list(_subscribers):
        try:
            q.put_nowait(entry)
        except asyncio.QueueFull:
            pass
    return entry


def history_for_canvas(canvas_id: str, limit: int = 300) -> list[dict]:
    """从库里读回某个画布的历史日志（重启后也能看到，用户 2026-10-21）。"""
    try:
        from .db import query
        rows = query(
            "SELECT task_id, source, level, message, ts FROM task_logs "
            "WHERE canvas_id=? AND source='视频日志' ORDER BY id DESC LIMIT ?",
            (canvas_id, limit),
        )
    except Exception:  # noqa: BLE001
        return []
    out = []
    for r in reversed(rows):
        out.append({
            "ts": r["ts"], "source": r["source"], "level": r["level"],
            "message": r["message"], "task_id": r["task_id"],
            "canvas_id": canvas_id,
        })
    return out


async def stream_events(canvas_id: str = "") -> AsyncIterator[str]:
    """SSE 生成器：先补发历史，再持续推送新日志。

    `canvas_id` 非空时**只推这个画布的生成日志**（用户 2026-10-21：
    「一个画布一个视频日志」）——避免 A 画布看到 B 画布的任务。
    """
    q: asyncio.Queue = asyncio.Queue(maxsize=200)
    _subscribers.add(q)

    def keep(entry: dict) -> bool:
        if not canvas_id:
            return True
        # 只有「视频日志」按画布隔离；豆包/系统/访问 都是通用日志，照常全局可见
        if entry.get("source") in _SCOPED_SOURCES:
            return entry.get("canvas_id") == canvas_id
        return True

    try:
        if canvas_id:
            for entry in history_for_canvas(canvas_id, 200):
                yield f"data: {json.dumps(entry, ensure_ascii=False)}\n\n"
        else:
            for entry in list(_history)[-100:]:
                yield f"data: {json.dumps(entry, ensure_ascii=False)}\n\n"
        while True:
            entry = await q.get()
            if not keep(entry):
                continue
            yield f"data: {json.dumps(entry, ensure_ascii=False)}\n\n"
    finally:
        _subscribers.discard(q)


def _publish_hub_entry(entry: dict) -> None:
    """把 hub 的日志条目映射进统一总线（唯一映射规则，两处共用）。"""
    _lvl = entry.get("level", "info")
    publish(
        "视频日志" if _lvl == "video" else "豆包",
        "info" if _lvl == "video" else _lvl,
        entry.get("message", ""),
        task_id=entry.get("task_id", ""),
        account_id=entry.get("account_id", ""),
        # ⚠️ 画布归属直接带过来（用户 2026-10-23：视频日志没有任何输出）：
        #   少了它就只能靠 provider_task_id 反查，而确认卡回来的那一刻
        #   本地任务还没写 provider_task_id → 反查失败 → **这条日志被丢弃**。
        canvas_id=entry.get("canvas_id", "") or "",
    )


def bridge_hub_logs_inproc() -> bool:
    """进程内模式：把 hub 的 LogHub **直接**接到统一日志总线。

    ⚠️⚠️ 用户 2026-10-21「实时日志根本没有返回豆包发送的参数」：
       合并之后 hub 不再是独立进程，`hub_log_forwarder()` 却还去连
       `http://127.0.0.1:8000/api/events` —— 8000 上什么都没有，
       那个循环每 5 秒静默失败一次，于是：
         · 「发给豆包的参数」「参数确认清单」「限流原因」一条都到不了前端
         · 前端靠「视频日志」条目才会出现「核对参数并提交」按钮 → 按钮永远不出现
       这里用纯内存回调桥接，不经过任何网络/端口。

    ⚠️⚠️ **必须挂到 app 真正用的那个 log_hub 实例上**（第二次踩坑）：
       `app.py` 是用 importlib 把 hub 以**顶层包名 `hub`** 加载进来的
       （`sys.modules["hub"] = ...; importlib.import_module("hub.server")`）。
       于是进程里同时存在两份模块：
         · `hub.logs`         ← runner/server 真正在用（要挂这个）
         · `backend.hub.logs` ← 我直接 `from .hub.logs import` 拿到的是**另一个对象**
       挂错实例 → sink 永远不会被调用 → 面板里依旧一条豆包日志都没有。
       ✅ 先按 app 的加载方式取 `hub.logs.log_hub`，取不到再退回相对导入。
    """
    import importlib
    import sys as _sys

    _hub_log = None
    if "hub" in _sys.modules:
        try:
            _hub_log = getattr(importlib.import_module("hub.logs"), "log_hub", None)
        except Exception:  # noqa: BLE001
            _hub_log = None
    if _hub_log is None:
        try:
            from .hub.logs import log_hub as _hub_log  # type: ignore[no-redef]
        except Exception:  # noqa: BLE001
            return False
    try:
        _hub_log.add_sink(_publish_hub_entry)
    except Exception:  # noqa: BLE001
        return False

    # 把历史日志补发一遍：用户在任务**已经跑起来之后**才刷新页面 / 重启服务时，
    # 也能立刻看到「发送给豆包的参数」，而不是必须等下一次生成。
    try:
        for _e in _hub_log.history(300):
            _publish_hub_entry(_e)
    except Exception:  # noqa: BLE001
        pass
    return True


async def hub_log_forwarder() -> None:
    """后台任务：**仅独立进程模式**订阅 hub 的 SSE 并转投统一日志总线。

    进程内模式由 `bridge_hub_logs_inproc()` 直接旁路（见其说明），
    这时本协程立即返回，避免无意义地每 5 秒连一次不存在的端口。
    """
    import httpx

    from .hub_client import hub_base, hub_inproc

    if hub_inproc():
        return

    while True:
        try:
            async with httpx.AsyncClient(base_url=hub_base(), timeout=None) as client:
                async with client.stream("GET", "/api/events") as resp:
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        try:
                            data = json.loads(line[5:].strip())
                        except Exception:
                            continue
                        # ⚠️ 用户 2026-10-21：hub 用 level='video' 标记
                        #   「视频日志」（豆包发来的参数确认清单等）→ 这里映射成
                        #   source='视频日志'，前端日志面板按它分分类。
                        _publish_hub_entry(data)
        except Exception:
            # hub 未启动或连接断开时静默重试
            pass
        await asyncio.sleep(5)


# ── 运行全量日志：把后端自身的访问/错误日志也并进来 ────────────────────
# 之前只转发 hub 的日志，前端日志面板里看不到本服务发生了什么，
# 外接模型调用、4xx/5xx 这些最需要排查的东西恰好是空的。

_LEVEL_MAP = {
    "critical": "error", "error": "error", "exception": "error",
    "warning": "warn", "warn": "warn", "info": "info", "debug": "info",
}

# ── 访问日志降噪 ────────────────────────────────────────────────────────
# ⚠️⚠️ 用户 2026-10-21「实时日志根本没有返回豆包发送的参数」的第二层原因：
#   前端每 1.5s 轮询 /api/tasks、每 3s 拉 /api/hub/state，uvicorn 的 access log
#   全被灌进总线 —— 实测 **16 秒刷了 195 条**，而总线历史上限只有 500 条，
#   等于**40 秒就把豆包日志（参数、确认清单、限流原因）挤干净**。
#   用户打开日志面板，看到的永远是满屏 "GET /api/tasks 200"。
# ✅ 轮询型 GET 且 2xx 的一律丢掉；4xx/5xx、以及任何写操作（POST/PUT/DELETE）照常保留 ——
#   那些才是排查时要看的东西。
_NOISY_GET_PREFIXES = (
    "/api/tasks", "/api/version", "/api/hub/state", "/api/hub/task/",
    "/api/hub/tasks", "/api/logs/events", "/api/hub/events", "/api/logs/recent",
    "/api/deepseek/accounts", "/api/canvases/", "/api/files/", "/api/settings",
    "/hub/api/state", "/hub/api/tasks", "/favicon", "/assets/",
)


def _is_access_noise(msg: str) -> bool:
    """轮询噪声（GET 且 2xx 的高频接口）→ True，不投总线。"""
    import re
    m = re.search(r'"(GET|HEAD) (\S+) HTTP/[\d.]+" (\d{3})', msg)
    if not m:
        return False
    path, code = m.group(2), int(m.group(3))
    return code < 400 and path.startswith(_NOISY_GET_PREFIXES)


class BusLogHandler(logging.Handler):
    """logging.Handler：把 Python 日志转投到统一总线。"""

    def __init__(self, source: str = "系统") -> None:
        super().__init__()
        self.source = source

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            if not msg or msg.startswith("GET /api/logs/events"):
                return  # 避免日志接口自己刷自己
            if self.source == "访问" and _is_access_noise(msg):
                return
            publish(self.source, _LEVEL_MAP.get(record.levelname.lower(), "info"),
                    f"{record.name.split('.')[-1]}: {msg}" if record.name else msg)
        except Exception:
            pass


def install_bus_logging(level: int = logging.INFO) -> None:
    """把 uvicorn / 本服务的日志接进总线（app 启动时调用一次即可）。"""
    for name in ("uvicorn.access", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.setLevel(logging.INFO if name.endswith("access") else level)
        if not any(isinstance(h, BusLogHandler) for h in lg.handlers):
            lg.addHandler(BusLogHandler("访问" if name.endswith("access") else "服务"))

    # 业务 logger（custom_models 等用 `log = logging.getLogger("workbench")`）：
    # 之前既没挂 handler 也没开 propagate，导致 _log.info(...) 完全静默 ——
    # 外接模型调用成功/失败在日志面板里一个字都看不到。
    biz = logging.getLogger("workbench")
    biz.setLevel(level)
    if not any(isinstance(h, BusLogHandler) for h in biz.handlers):
        h = BusLogHandler("外接模型")
        h.setFormatter(logging.Formatter("%(message)s"))
        biz.addHandler(h)
    # 根logger（uvicorn 启动时会把 root 设为 WARNING，别让业务日志被 propagate 吃掉）
    root = logging.getLogger()
    if not any(isinstance(h, BusLogHandler) for h in root.handlers):
        root.addHandler(BusLogHandler("系统"))


def get_logger(name: str = "workbench") -> logging.Logger:
    """业务代码统一从这里取 logger，保证一定挂在日志总线上。"""
    lg = logging.getLogger(name)
    if not any(isinstance(h, BusLogHandler) for h in lg.handlers):
        lg.setLevel(logging.INFO)
        lg.addHandler(BusLogHandler("外接模型" if name == "workbench" else "系统"))
        lg.propagate = False   # 只走总线，别被 root 的 handler 重复投递
    return lg


# 业务代码直接用：from ..log_bus import log
log = logging.getLogger("workbench")
