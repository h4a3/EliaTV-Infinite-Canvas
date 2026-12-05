# -*- coding: utf-8 -*-
"""生成任务轮询器：把生成任务统一推进到落盘。

## 谁会被这里推进

只有 `provider == 'doubao'` 的任务会走 hub 轮询（`_poll_doubao`）。
**其他 provider（image / video / audio / custom，即所有外接模型）不会** ——
它们在提交时就是同步或一次性拿结果的，不存在「上游 task_id 要回头查」的情况。

## 但它们仍需要超时兜底

一个提交后没写回结论的任务（上游挂了/返回格式不认识/进程重启丢在中间）
会永远停在 `running`，前端进度条就**停在 96% 不动**（用户实测报过）。
所以 `poll_once` 里对所有 running 任务都做一次超时检查：
超过 `_TASK_TIMEOUT_MIN` 分钟没有结论 → 判 failed，并把原因写清楚。
"""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from pathlib import Path
from datetime import datetime, timedelta

import httpx

from . import hub_client
from .db import FILES_DIR, execute, new_id, now, query
from .log_bus import get_logger

log = get_logger("task_poller")


POLL_INTERVAL = 3.0
# 任务多久没结论就判超时。豆包生视频实测要 1~3 分钟，给到 12 分钟足够宽松，
# 又不至于让用户对着转圈干等太久。
_TASK_TIMEOUT_MIN = 12


def _is_stale(t: dict) -> bool:
    """running 任务是否已经超时（没有任何结论变化）。"""
    stamp = t.get("updated_at") or t.get("created_at")
    if not stamp:
        return False
    try:
        ts = datetime.fromisoformat(str(stamp))
    except ValueError:
        return False
    # ⚠️ `db.now()` 返回的是**字符串**（isoformat），不是 datetime ——
    #    直接 `now() - ts` 会 TypeError。这里自己取 datetime.now()。
    return (datetime.now() - ts) > timedelta(minutes=_TASK_TIMEOUT_MIN)


def hub_output_path(video_file: str) -> Path | None:
    """把 hub 任务里的 `video_file`（文件名）解析成本地绝对路径。

    ⚠️ 为什么直接读文件而不用 HTTP 拿：
      hub 的 `/output` 是 `app.mount("/output", StaticFiles(directory=OUTPUT_DIR))`。
      在**进程内 ASGI 直连**（ASGITransport，无真实 server 的 `root_path`）下，
      StaticFiles 会去连 `http://127.0.0.1:8000` → 恒定 502
      「upstream connect failed … os error 10061」。
      实测同一进程内 `/api/state` 走 hub_request 返回 200，**只有 StaticFiles 坏**。
      而 hub 产物本来就是公开目录里的文件，直接读最稳。

    返回 None 表示 hub 模块不可用（此时调用方应回退到旧的 HTTP 方式）。
    """
    if not video_file:
        return None
    # 防目录穿越：只接受文件名，不接受 ../ 之类
    name = Path(str(video_file)).name
    if not name:
        return None
    try:
        from .hub.config import OUTPUT_DIR
    except Exception:  # noqa: BLE001
        return None
    return Path(OUTPUT_DIR) / name


async def _save_video(data: bytes, name_hint: str) -> str:
    fid = new_id()
    path = FILES_DIR / f"{fid}.mp4"
    path.write_bytes(data)
    execute(
        "INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
        (fid, name_hint or fid, "video/mp4", "video", len(data), str(path), now()),
    )
    return fid


def _update_result(task_id: str, result: dict, **fields) -> None:
    execute(
        "UPDATE tasks SET result=?, updated_at=?, " + ", ".join(f"{k}=?" for k in fields) +
        " WHERE id=?",
        (json.dumps(result, ensure_ascii=False), now(), *fields.values(), task_id),
    )


async def poll_once() -> None:
    rows = query("SELECT * FROM tasks WHERE status IN ('queued','running')")
    for t in rows:
        try:
            # ⚠️ **超时兜底**（2026-10-16 修）：以前只有 doubao 走轮询，
            # 其他 provider（image / video / audio / custom）的 running 任务
            # **永远没人推进** —— 实测一个 `provider=image` 的外接生图任务卡在
            # 「模型正在绘制…」无限期，前端进度条就停在 96% 不动。
            # 现在：超过阈值还没结论，一律判为 failed 并说清原因，
            # 而不是让用户对着一个永远转圈的进度条。
            if _is_stale(t):
                execute(
                    "UPDATE tasks SET status='failed', error=?, updated_at=? WHERE id=?",
                    (f"任务超过 {_TASK_TIMEOUT_MIN} 分钟仍无结果，已自动结束"
                     f"（{t['provider']} 上游可能没有回调，或返回格式不被识别）"
                     "。请重试，或换一个模型试试）", now(), t["id"]),
                )
                continue
            if t["provider"] == "doubao":
                await _poll_doubao(t)
        except Exception as exc:  # 单任务异常不影响其他任务
            execute(
                "UPDATE tasks SET status='failed', error=?, updated_at=? WHERE id=?",
                (str(exc)[:500], now(), t["id"]),
            )


async def _poll_doubao(t: dict) -> None:
    # ⚠️⚠️ **必须按 id 精确查**（用户 2026-10-18 报障：任务一直生成不出来，
    #    节点红条提示「hub 中未找到该任务（hub 可能重启过），请重试」）。
    #   原来拉 `/api/tasks` 再 `find` —— 而那个接口**只返回最近 30 条**，
    #   任务一多（实测 50 条）目标就被挤出列表 → **误判成"hub 重启过"** → 标记失败。
    #   结果：视频其实正在豆包那边好好生成，却被前端判成失败、进度条卡在 97%。
    # ✅ 用按 id 精确查询的 `/api/task/{id}`（本轮新加）。
    pid = t["provider_task_id"]
    r = await hub_client.hub_request("GET", f"/api/task/{pid}")
    if r.status_code == 404:
        # 精确查也 404 → 才真的是 hub 重启（内存任务表丢了）
        execute(
            "UPDATE tasks SET status='failed',"
            " error='豆包会话已失效（服务可能重启过），本次生成已中断，请重新提交',"
            " updated_at=? WHERE id=?", (now(), t["id"]))
        return
    r.raise_for_status()
    body = r.json()
    hub_task = body.get("task") if body.get("ok") else None
    if hub_task is None:
        execute(
            "UPDATE tasks SET status='failed',"
            " error='豆包会话已失效（服务可能重启过），本次生成已中断，请重新提交',"
            " updated_at=? WHERE id=?", (now(), t["id"]))
        return
    status = hub_task.get("status", "")
    if status == "failed" or hub_task.get("error"):
        err = hub_task.get("error") or "豆包生成失败"
        # 豆包自动声明后重新排队：切换到新任务继续跟踪，先显示“正在重新生成”
        m = re.search(r"新任务\s+([0-9a-f]+)\s+已加入队列", err)
        if m:
            new_provider_task_id = m.group(1)
            execute(
                "UPDATE tasks SET status='running', provider_task_id=?, error=NULL, result=?, updated_at=? WHERE id=?",
                (new_provider_task_id,
                 json.dumps({"progress": "已自动声明，正在重新生成…"}, ensure_ascii=False),
                 now(), t["id"]),
            )
            return
        execute("UPDATE tasks SET status='failed', error=?, updated_at=? WHERE id=?",
                (err, now(), t["id"]))
    elif status == "done" or hub_task.get("video_file"):
        vf = hub_task.get("video_file")
        if not vf:
            execute("UPDATE tasks SET status='failed', error='豆包任务完成但未返回视频文件',"
                    "updated_at=? WHERE id=?", (now(), t["id"]))
            return
        # ⚠️ 这里**不能**走 HTTP —— 连 `hub_request`（进程内 ASGI 直连）也不行。
        # 实测：hub 的 `/output` 是 `app.mount(..., StaticFiles(...))`，
        # 而 StaticFiles 在 ASGI 直连（没有真实 server 的 root_path/scope）下
        # 会去连 `http://127.0.0.1:8000` → 恒定 502
        # 「upstream connect failed … os error 10061」。
        # 而 hub 的进程内 app 明明是好的（`/api/state` 走 hub_request 返回 200）——
        # 只有 StaticFiles 这一条路坏了。
        #
        # 正解：**直接读文件**。hub 的 OUTPUT_DIR 是公开的目录布局，
        # 由 `hub.config` 提供；这里按同样的路径读，最稳、最快、零网络。
        # ⚠️ 别再加 `from .hub_client import hub_output_path` —— 这个函数就定义在
        # **本文件**第 51 行，hub_client 里没有它。那行 import 会让每个视频
        # 在「已生成完成、准备落盘」这一步抛 ImportError，用户看到的就是
        # 「视频生成时 cannot import name 'hub_output_path'」，片子在豆包那边
        # 明明已经生成好了（差点被误判成生成失败）。
        try:
            local = hub_output_path(vf)
            if not local or not Path(local).is_file():
                raise FileNotFoundError(f"hub 产物文件不存在：{vf}")
            fid = await _save_video(Path(local).read_bytes(), vf)
        except Exception as exc:  # noqa: BLE001
            # ⚠️ **豆包已经把片子生成出来了**，绝不能因为「保存到本地」这步失败
            # 就当成生成失败 —— 那等于把用户已经花掉额度换来的成片丢掉。
            # 这里把 hub 的文件名记进 result，`tests/fix_lost_videos.py` 可以
            # 按它一键补回（不用重新生成、不再消耗额度）。
            old = json.loads(t["result"] or "{}")
            old["hub_video_file"] = vf
            execute(
                "UPDATE tasks SET status='failed', error=?, result=?, updated_at=? WHERE id=?",
                (f"视频已生成，但保存到本地失败：{type(exc).__name__}: {exc}"
                 f"（成片仍在豆包产物目录 {vf}，可运行 tests/fix_lost_videos.py 补回）",
                 json.dumps(old, ensure_ascii=False), now(), t["id"]))
            return
        execute(
            "UPDATE tasks SET status='done', file_id=?, result=?, updated_at=? WHERE id=?",
            (fid, json.dumps({
                "video_name": vf,
                "duration_actual": hub_task.get("duration_actual"),
                "account_id": hub_task.get("account_id"),
            }, ensure_ascii=False), now(), t["id"]))
    else:
        message = hub_task.get("message") or ""
        account_id = hub_task.get("account_id") or ""
        conv_id = hub_task.get("conversation_id") or ""
        result = json.loads(t["result"] or "{}")
        changed = (result.get("progress") != message
                   or result.get("account_id") != account_id
                   or (conv_id and result.get("conversation_id") != conv_id))
        result["progress"] = message
        if account_id:
            result["account_id"] = account_id
        # ⚠️⚠️ **把豆包会话 id 持久化**（用户 2026-10-18 要求「生成视频前就要
        #   有对话名和对话 id，重启后也知道是哪个视频节点」）：
        #   hub 的任务表在**内存里**，重启即失忆 → 只有存进本地 DB 才留得住。
        #   有了它，即使 hub 全军覆没，也能凭这个 id 直接去豆包把视频捞回来，
        #   **不用重新生成、不消耗额度**。
        if conv_id:
            result["conversation_id"] = conv_id
        if changed:
            execute("UPDATE tasks SET status='running', result=?, updated_at=? WHERE id=?",
                    (json.dumps(result, ensure_ascii=False), now(), t["id"]))


async def _recover_from_disk() -> None:
    """启动时按磁盘产物补齐「已生成但没落库」的任务（用户 2026-10-18）。

    ⚠️⚠️ 为什么必须有这一步（用户报障：hub 重启后节点内容丢失）：
       `poll_once` 靠**向 hub 查任务状态**来决定要不要落库。而 hub 的任务表在**内存里**，
       一重启就全清空 → 轮询查不到那些任务 → `file_id` **永远写不进去** →
       前端拿不到视频，节点就显示成「内容丢失」。
       ⚠️ 但**成片文件其实还在磁盘上**（hub 的产物目录）—— 额度已经花了，不能白丢。
       ✅ 启动时扫一遍：凡是 `result.hub_video_file` 指向的文件在磁盘上还在，
          就补 `files` 记录 + 回填 `tasks.file_id`。
       （手动版：`tests/recover_from_disk.py`，逻辑一致。）
    """
    try:
        rows = query(
            "SELECT id, result FROM tasks "
            "WHERE provider='doubao' AND status IN ('failed','done')"
        )
        fixed = 0
        for r in rows:
            try:
                res = json.loads(r["result"] or "{}")
            except (TypeError, ValueError):
                continue
            if res.get("file_id"):
                continue
            name = res.get("hub_video_file") or res.get("video_name")
            # ⚠️ 没有文件名但**有豆包会话 id**（用户 2026-10-18 要求）：
            #   说明生成过、只是还没落盘 —— 记下来，留给「按会话 id 找回」那条路。
            if not name and res.get("conversation_id"):
                execute(
                    "UPDATE tasks SET error=?, updated_at=? WHERE id=?",
                    (f"豆包会话 {res['conversation_id']} 仍在生成中，"
                     f"服务重启后未能接续跟踪；可在豆包网页查看该会话，"
                     f"或运行 tests/recover_by_conversation.py 按会话 id 找回。",
                     now(), r["id"]))
                continue
            if not name:
                continue
            try:
                src = hub_output_path(Path(str(name)).name)
            except Exception:  # noqa: BLE001
                continue
            if not src or not Path(src).is_file():
                continue
            data = Path(src).read_bytes()
            fid = uuid.uuid4().hex[:12]
            vp = Path(f"data/files/{fid}.mp4")
            vp.parent.mkdir(parents=True, exist_ok=True)
            vp.write_bytes(data)
            execute(
                "INSERT OR IGNORE INTO files(id,name,mime,kind,size,path,created_at)"
                " VALUES(?,?,?,?,?,?,?)",
                (fid, Path(str(name)).name, "video/mp4", "video",
                 len(data), str(vp), now()),
            )
            res["file_id"] = fid
            res["recovered_from"] = str(src)
            res.pop("hub_video_file", None)
            execute(
                "UPDATE tasks SET status='done', file_id=?, result=?, error=NULL,"
                " updated_at=? WHERE id=?",
                (fid, json.dumps(res, ensure_ascii=False), now(), r["id"]),
            )
            fixed += 1
            log.info(f"已从磁盘补回视频：任务 {r['id']} → {fid}")
        if fixed:
            log.info(f"启动自愈：共补回 {fixed} 条已生成但未落库的视频")
    except Exception as exc:  # noqa: BLE001
        log.warn(f"启动自愈（磁盘补回）跳过：{exc}")


async def start_poller() -> None:
    # ⚠️ 先补齐再开轮询：顺序反了的话，第一轮会先读到「没落库」的旧状态。
    await _recover_from_disk()

    async def loop() -> None:
        while True:
            try:
                await poll_once()
            except Exception:
                pass
            await asyncio.sleep(POLL_INTERVAL)

    asyncio.create_task(loop())
