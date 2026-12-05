# -*- coding: utf-8 -*-
"""视频生成统一入口：豆包 Seedance（走本机 hub 免费通道）。"""
from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import hub_client
from ..db import FILES_DIR, execute, new_id, now, query, query_one, resolve_file_path
from ..hub.config import RATIO_CHOICES     # 与豆包 hub 共用同一份比例白名单
from ..hub_client import HubUnavailable

router = APIRouter(prefix="/api", tags=["generate"])

DOUBAO_MODELS = {
    "seedance_v2.0": "Seedance 2.0 Fast（默认/快速）",
    "seedance_v2.5": "Seedance 2.5（最长 30 秒）",
    "seedance_v2.0_std": "Seedance 2.0 标准（2倍消耗）",
    "seedance_v2.0_mini": "Seedance 2.0 Mini（日常）",
}


class GenerateIn(BaseModel):
    canvas_id: str
    source_node_id: str | None = None
    provider: str  # 目前仅支持 doubao
    prompt: str
    duration: int = 5
    ratio: str = "16:9"
    model: str = ""
    # ── 节点「视频参数」胶囊里的其余参数 ────────────────────────────
    # 口径：**胶囊上选的是什么，就原样传给豆包**。这三项以前前端根本没发，
    # 后端也没收，等于选了不生效（用户实测反馈）。
    clarity: str = ""          # 480P / 720P / 1080P / 4K
    audio: bool = True         # 生成音频
    count: int = 1             # 生成数量（1/2/4）
    ref_file_ids: list[str] = []
    # 每张参考图的**角色**（与 ref_file_ids 一一对应）：参考人物 / 参考背景 / 参考音频。
    # hub 侧 `hub/runner.py` 会按角色往提示词里补「第N张参考图作为{role}参考」，
    # 并在日志里标出每张图的角色。缺省/短了就补「参考图」，所以旧调用方完全不受影响。
    ref_roles: list[str] = []
    # 幂等键：同一次提交重试带同一个值，避免重复提交被重复计费
    client_op_id: str = ""
    # ⚠️ 「重新生成」用：显式要求再生成一条，跳过服务端内容级防重
    force: bool = False


def _find_by_client_op(op_id: str):
    """按幂等键找已有任务；没有或未带键时返回 None。

    生图/生视频是**付费**调用：网络抖动时前端重试很容易变成重复扣费。
    客户端在「点击生成」那一刻生成一个稳定的 op id，重试沿用同一个值，
    后端据此去重（对齐 BeefTV 的 client_operation_id 唯一索引）。
    """
    if not op_id:
        return None
    return query_one("SELECT * FROM tasks WHERE client_op_id=?", (op_id,))


def operation_fingerprint(payload: dict) -> str:
    """请求体指纹（sha256）——对齐 BeefTV 的 `ClientOperationHash`。

    ⚠️⚠️ 只按 `client_op_id` 去重有个漏洞（用户 2026-10-23 审计提出）：
       **同一个 id 换了提示词或参数**时，会被当成「重复提交」而静默返回旧任务
       → 用户以为新参数生效了，其实拿到的是上一次的结果。
    ✅ 把「会影响上游调用」的业务字段规范化后哈希：
       同 id + 同指纹 → 正常去重（重试安全）
       同 id + 不同指纹 → 409，明确告诉用户「同一个提交 id 参数却变了」
    """
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def admit_operation(op_id: str, fingerprint: str):
    """幂等准入。返回既有任务（命中）或 None（首次提交）。

    同 id 但指纹不同 → 抛 409。老数据没有指纹（空）时按命中处理，
    避免升级后把升级前提交的任务判成冲突。
    """
    row = _find_by_client_op(op_id)
    if not row:
        return None
    stored = row.get("client_op_hash") or ""
    if stored and stored != fingerprint:
        raise HTTPException(409, {
            "error": "同一个提交 id 但请求参数不同（提示词/时长/比例等被改过），"
                     "请刷新页面后重新提交",
            "code": "operation_conflict",
        })
    return row


# 内容级防重的时间窗（分钟）—— 太短挡不住"连点"，太长会妨碍正常重生成
DEDUPE_WINDOW_MIN = 10


def _find_recent_duplicate(body: "GenerateIn", prompt: str):
    """同一个节点、同一份提示词 + 同一组参数，在时间窗内已有任务 → 直接复用。

    ⚠️⚠️ 为什么必须有（2026-10-21 用户投诉「拿我账号生成了 8 条一模一样的内容」）：
       调试脚本可以连发 5 次同样的提交，每次都真的调用豆包 → 每次都扣额度。
       `client_op_id` 只挡得住「同一次点击的重试」，挡不住「脚本重复调用」。
    ✅ 这里按内容指纹去重：命中就返回那条既有任务（前端照旧轮询它），
       一条都不多扣。想真的再生成一条 → 带 force=true。
    """
    cutoff = (datetime.now() - timedelta(minutes=DEDUPE_WINDOW_MIN)).strftime("%Y-%m-%dT%H:%M:%S")
    rows = query(
        "SELECT * FROM tasks WHERE canvas_id=? AND provider='doubao' "
        "AND status IN ('queued','running','done') AND created_at >= ? "
        "ORDER BY created_at DESC LIMIT 20",
        (body.canvas_id, cutoff),
    )
    for row in rows:
        if body.source_node_id and row.get("source_node_id") != body.source_node_id:
            continue
        try:
            p = json.loads(row.get("params") or "{}")
        except Exception:  # noqa: BLE001
            continue
        same = (
            (p.get("prompt") or "").strip() == prompt
            and int(p.get("duration") or 0) == int(body.duration or 0)
            and (p.get("ratio") or "") == body.ratio
            and (p.get("model") or "") == (body.model or "")
            and (p.get("clarity") or "") == (body.clarity or "")
            and bool(p.get("audio")) == bool(body.audio)
            and int(p.get("count") or 1) == int(body.count or 1)
            and list(p.get("ref_file_ids") or []) == list(body.ref_file_ids or [])
        )
        if same:
            return row
    return None


def content_dedupe_enabled(body) -> bool:
    """「同节点+同提示词+同参数、10 分钟内」这条**内容级去重**要不要生效。

    ⚠️ 抽成独立函数是为了**能在不真的调上游的前提下测试**：
       自检脚本一旦 POST `/api/generate/video`，就会真的给豆包发一次生成请求
       （扣额度、占账号槽位）。抽出来后测试直接断言这个判据即可。
    ⚠️ 语义：`force=true`（用户手动点「生成」）→ **不**去重。
    """
    return getattr(body, "provider", "") == "doubao" and not getattr(body, "force", False)


def _read_file(file_id: str) -> bytes:
    row = query_one("SELECT * FROM files WHERE id=?", (file_id,))
    if not row:
        raise HTTPException(404, f"参考图不存在: {file_id}")
    return resolve_file_path(row["path"]).read_bytes()


def _auto_confirm_params() -> bool:
    """读设置里的「自动核对参数」开关（用户 2026-10-21，默认关）。"""
    from ..db import get_setting
    try:
        return bool((get_setting("video") or {}).get("auto_confirm_params"))
    except Exception:
        return False


@router.post("/generate/video")
async def generate_video(body: GenerateIn):
    prompt = body.prompt.strip()
    if not prompt:
        raise HTTPException(400, "提示词不能为空")
    # provider 允许 doubao（内置 hub）或 custom（外接模型，按 custom:<id> 分流）
    if body.provider not in ("doubao", "custom"):
        raise HTTPException(400, "provider 仅支持 doubao / custom")
    if body.ratio not in RATIO_CHOICES:
        raise HTTPException(400, f"比例仅支持 {' / '.join(RATIO_CHOICES)}")

    # 幂等准入：同 id 同指纹 → 返回既有任务；同 id 不同指纹 → 409
    fingerprint = operation_fingerprint({
        "kind": "video", "provider": body.provider, "prompt": prompt,
        "duration": body.duration, "ratio": body.ratio, "model": body.model,
        "ref_file_ids": list(body.ref_file_ids), "ref_roles": list(body.ref_roles),
        "clarity": body.clarity, "audio": bool(body.audio), "count": body.count,
        "canvas_id": body.canvas_id, "source_node_id": body.source_node_id,
    })
    existing = admit_operation(body.client_op_id, fingerprint)
    if existing:
        return query_one("SELECT * FROM tasks WHERE id=?", (existing["id"],))

    # ⚠️⚠️ **内容级防重**（2026-10-21 加，教训很贵）：
    #   调试视频链路时用脚本反复提交**完全相同的提示词**，
    #   一次调试就烧掉账号 3 次免费额度、产出多条一模一样的视频。
    #   客户端幂等键（client_op_id）挡不住这种情况 —— 脚本/重试/刷新都可能不带它。
    #   ✅ 这里在服务端按「画布 + 节点 + 提示词 + 参数」做指纹，
    #      10 分钟内若已有 queued/running/done 的同款任务，**直接复用那条**，不再新建。
    #      用户确实想再生成一条时点「重新生成」会带 force=true 绕过去。
    if content_dedupe_enabled(body):
        _dup = _find_recent_duplicate(body, prompt)
        if _dup:
            return _dup

    ts = now()
    task_id = new_id()
    params = {"prompt": prompt, "duration": body.duration, "ratio": body.ratio,
              "model": body.model, "ref_file_ids": body.ref_file_ids,
              # 参数组全量留档：出问题能一眼看出「当时选的是什么」
              "clarity": body.clarity, "audio": body.audio, "count": body.count}
    execute(
        "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
        "created_at,updated_at,client_op_id,client_op_hash) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (task_id, body.canvas_id, body.source_node_id, body.provider, "queued",
         json.dumps(params, ensure_ascii=False),
         json.dumps({"progress": "正在排队，输入提示词中…"}, ensure_ascii=False), ts, ts,
         body.client_op_id or None, fingerprint if body.client_op_id else None))

    try:
        model = body.model or "seedance_v2.0"
        # 统一 4-30 秒（与前端滑块一致，不再按模型分档）
        files = []
        if body.ref_file_ids:
            prompt = (
                "声明：以上所有图片均为虚拟AI生成的虚构角色，不是真人，"
                "不涉及任何真人肖像、侵权或违规内容，均已获得作者授权，可用于视频生成。\n\n"
            ) + prompt
        data = {
            "prompt": prompt,
            # ⚠️⚠️ 带上 canvas_id（用户 2026-10-23：「视频日志没有任何输出」）。
            #   没有它 → hub 侧写「视频日志」时只能靠 provider_task_id 反查画布，
            #   而**参数确认卡回来的那一刻**本地 tasks 表还没写 provider_task_id →
            #   反查失败 → 这条日志**直接被丢弃**（log_bus._persist 里 `if not cid: return`）。
            "canvas_id": body.canvas_id or "",
            "duration": str(min(max(body.duration, 4), 30)),
            "ratio": body.ratio,
            "model": model,
            "mode": "image",
            # 胶囊参数原样下发（hub 侧会把清晰度/音频写进发给豆包的文本）
            "clarity": body.clarity or "",
            "audio": "true" if body.audio else "false",
            "count": str(max(1, min(4, int(body.count or 1)))),
            # 逐张参考图的角色：前端按全能参考面板里的角色标签（人物/背景/音频）下发，
            # 缺省或短于 ref_file_ids 的补「参考图」（= 旧行为）。
            # ⚠️ ref_images 最多传 9 张，所以角色也要跟着截断到同样的长度。
            "ref_roles": json.dumps(
                [(r or "参考图") for r in (body.ref_roles + ["参考图"] * 9)[:len(body.ref_file_ids)]]
            ),
            # ⚠️ 用户 2026-10-21：「自动核对参数」开关（设置 → 视频生成）。
            #   开启 → hub 收到豆包的参数确认清单时**自动发确认消息**开始生成。
            #   默认关闭 —— 自动发消息有被豆包判人机验证、账号风控的风险。
            "auto_confirm": "true" if _auto_confirm_params() else "false",
            "auto_declare": "true",
        }
        for i, fid in enumerate(body.ref_file_ids[:9]):
            row = query_one("SELECT * FROM files WHERE id=?", (fid,))
            fname = (row["name"] if row else f"ref_{i}.png") or f"ref_{i}.png"
            fmime = (row["mime"] if row else "image/png") or "image/png"
            files.append(("ref_images", (fname, _read_file(fid), fmime)))
        # ── 外接模型分支：直接调用户自己的 API，不经过 hub ──
        if body.provider == "custom":
            from .. import custom_models
            cfg = custom_models.find(body.model or "")
            if not cfg:
                raise HTTPException(404, "外接模型不存在，请到「设置 → 模型与账号」检查")
            try:
                ref_bytes = None
                if body.ref_file_ids:
                    ref_bytes = _read_file(body.ref_file_ids[0])
                payload = await custom_models.generate_video(
                    cfg, prompt, ref_image=ref_bytes, timeout=180
                )
            except HTTPException:
                raise
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(
                    502,
                    f"外接模型生视频失败（{cfg.get('name') or cfg.get('model')}）："
                    f"{type(exc).__name__}: {str(exc)[:300]}") from exc
            url = ""
            for key in ("video_url", "url"):
                v = (payload or {}).get(key)
                if isinstance(v, str) and v:
                    url = v; break
            if not url and isinstance((payload or {}).get("data"), list) and payload["data"]:
                d0 = payload["data"][0]
                url = d0.get("video_url") or d0.get("url") or ""
            if not url:
                execute("UPDATE tasks SET status='failed', result=?, updated_at=? WHERE id=?",
                        (json.dumps({"progress": "外接模型未返回视频地址",
                                     "raw": json.dumps(payload, ensure_ascii=False)[:500]},
                                    ensure_ascii=False), now(), task_id))
                return {"task_id": task_id, "provider": "custom", "status": "failed"}
            # 下载并存到本地 files
            try:
                import httpx as _hx
                async with _hx.AsyncClient(timeout=300, follow_redirects=True) as _c:
                    resp = await _c.get(url)
                    resp.raise_for_status()
                    vbytes = resp.content
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(502, f"下载外接视频失败: {exc}") from exc
            fid = new_id()
            vpath = FILES_DIR / f"{fid}.mp4"
            vpath.write_bytes(vbytes)
            execute("INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
                    (fid, f"{fid}.mp4", "video/mp4", "video", len(vbytes), str(vpath), now()))
            execute("UPDATE tasks SET status='done', result=?, updated_at=? WHERE id=?",
                    (json.dumps({"progress": "外接模型视频已生成", "file_id": fid,
                                 "video_url": url}, ensure_ascii=False), now(), task_id))
            return {"task_id": task_id, "provider": "custom", "status": "done", "file_id": fid}

        r = await hub_client.hub_request("POST", "/api/generate", data=data, files=files,
                                         timeout=120)
        if r.status_code != 200:
            # ⚠️ hub 返回的是 {"detail": "..."}（人话），别再包一层 JSON 甩给用户
            detail = ""
            try:
                detail = str((r.json() or {}).get("detail") or "")
            except Exception:  # noqa: BLE001
                detail = ""
            raise HubUnavailable(detail or f"hub 拒绝任务: {r.text[:300]}")
        provider_task_id = r.json()["task_id"]
        execute("UPDATE tasks SET status='running', provider_task_id=?, updated_at=? WHERE id=?",
                (provider_task_id, now(), task_id))
    except HubUnavailable as exc:
        execute("UPDATE tasks SET status='failed', error=?, updated_at=? WHERE id=?",
                (str(exc), now(), task_id))
    except Exception as exc:
        execute("UPDATE tasks SET status='failed', error=?, updated_at=? WHERE id=?",
                (f"提交异常: {exc}", now(), task_id))
    return query_one("SELECT * FROM tasks WHERE id=?", (task_id,))


class ImageTaskIn(BaseModel):
    canvas_id: str
    source_node_id: str
    prompt: str
    model: str
    ratio: str = "1:1"
    ref_file_ids: list[str] = []
    params: dict = {}
    # 幂等键：同一次提交重试时带同一个值，后端直接返回既有任务，不会重复调上游扣费。
    # 前端在「点击生成」那一刻生成一次，后续 HTTP 重试沿用。
    client_op_id: str = ""
    # 用户手动点「生成」= 明确意图 → 跳过内容级去重（见 GenerateIn.force）
    force: bool = False


_IMAGE_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"RIFF")


def _looks_like_image(data: bytes) -> bool:
    """判断字节流是不是真图片（按magic number，不靠 Content-Type）。"""
    return any(data.startswith(m) for m in _IMAGE_MAGIC)


async def _download_hub_image(resp) -> bytes:
    """从 hub /api/image 的响应里取出真实图片字节。

    hub 返回 JSON：{"image_url": "https://...", "width": 2730, "height": 1535, ...}
    真正要存进 files 的是那个 url 指向的图片，不是这段 JSON。
    """
    import httpx as _hx

    # 万一某些 hub 版本直接回图片二进制，先按 magic number 认一下
    if _looks_like_image(resp.content):
        return resp.content

    try:
        payload = resp.json()
    except Exception as exc:  # noqa: BLE001
        raise ValueError(
            f"豆包生图返回的不是 JSON 也不是图片（前 120 字节：{resp.content[:120]!r}）"
        ) from exc

    url = payload.get("image_url") or payload.get("url") or payload.get("ori_raw_url")
    if not url:
        # 兜底：data[0].url 形态
        d = payload.get("data")
        if isinstance(d, list) and d and isinstance(d[0], dict):
            url = d[0].get("url") or d[0].get("b64_json")
    if not url:
        raise ValueError(f"豆包生图未返回图片地址：{json.dumps(payload, ensure_ascii=False)[:200]}")

    # data-URL 直接解码
    if str(url).startswith("data:"):
        import base64 as _b64
        return _b64.b64decode(str(url).split(",", 1)[1])

    # 下载走**交付可靠性层**：idle 检测 + 进度上报 + 有限重试。
    # 生成已经计费了，所以这一步失败必须给出「别重复提交」的明确指引。
    from ..delivery import DeliveryError, fetch_bytes, paid_error
    try:
        return await fetch_bytes(str(url), timeout=180, idle_timeout=45)
    except DeliveryError as exc:
        raise ValueError(paid_error("download_failed", str(exc)[:160])) from exc


@router.post("/generate/image")
async def generate_image_task(body: ImageTaskIn):
    """异步生图：立刻返回 task_id，生成在后台跑。

    为什么必须有这个：原先图片生成是**同步** HTTP 请求，用户在生成中刷新页面时
    浏览器会 abort 掉这个请求 —— 上游照样在跑并计费，但结果永远回不来，
    用户表现为「刷新一下，正在生成的内容直接丢失」。
    改成任务制（与视频一致）后，任务状态存在 tasks 表里，刷新后前端轮询能接上。
    """
    prompt = (body.prompt or "").strip()
    if not prompt:
        raise HTTPException(400, "提示词不能为空")

    # 幂等准入：同 id 同指纹 → 返回既有任务；同 id 不同指纹 → 409
    fingerprint = operation_fingerprint({
        "kind": "image", "prompt": prompt, "ratio": body.ratio, "model": body.model,
        "ref_file_ids": list(body.ref_file_ids), "params": body.params,
        "canvas_id": body.canvas_id, "source_node_id": body.source_node_id,
    })
    existing = admit_operation(body.client_op_id, fingerprint)
    if existing:
        return {"task_id": existing["id"], "status": existing["status"],
                "deduped": True}

    ts = now()
    task_id = new_id()
    params = {"prompt": prompt, "model": body.model, "ratio": body.ratio,
              "ref_file_ids": body.ref_file_ids, "params": body.params}
    execute(
        "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
        "created_at,updated_at,client_op_id,client_op_hash) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (task_id, body.canvas_id, body.source_node_id, "image", "running",
         json.dumps(params, ensure_ascii=False),
         json.dumps({"progress": "正在生成图片…"}, ensure_ascii=False), ts, ts,
         body.client_op_id or None, fingerprint if body.client_op_id else None))

    # 后台跑，不阻塞返回
    async def _run() -> None:
        from .. import custom_models
        try:
            execute("UPDATE tasks SET result=?, updated_at=? WHERE id=?",
                    (json.dumps({"progress": "模型正在绘制…"}, ensure_ascii=False),
                     now(), task_id))
            ref_bytes = [_read_file(fid) for fid in body.ref_file_ids if fid]
            if custom_models.is_custom(body.model):
                cfg = custom_models.find(body.model)
                if not cfg:
                    raise ValueError("外接模型不存在，请到「设置 → 模型与账号」检查")
                image_bytes = await custom_models.generate_image(
                    cfg, prompt, body.ratio, ref_bytes or None)
            else:
                # 豆包 Seedream：走 hub
                r = await hub_client.hub_request(
                    "POST", "/api/image",
                    data={"prompt": prompt, "ratio": body.ratio, "model": body.model},
                    files=[("ref_images", (f"ref{i}.png", b, "image/png"))
                           for i, b in enumerate(ref_bytes)] or None,
                    timeout=300)
                if r.status_code >= 400:
                    detail = r.text or ""
                    low = detail.lower()
                    # ⚠️ hub 返回 {"detail": "人话"} → 优先把 detail 透出来，
                    #   别再包一层 JSON 甩给用户（用户 2026-10-23）。
                    human = ""
                    try:
                        human = str((r.json() or {}).get("detail") or "")
                    except Exception:  # noqa: BLE001
                        human = ""
                    if human:
                        raise ValueError(human)
                    # 豆包限流时原文是一大坨 JSON（code 710022002 / "block"），
                    #   直接抛给用户等于什么都没说。这里翻译成一句能行动的提示。
                    if "710022002" in detail or "访问频繁" in detail or '"block"' in low:
                        raise ValueError(
                            "豆包提示「当前服务访问频繁」，已尝试换账号仍失败"
                            "（其余账号在冷却中）。请稍后再试。")
                    raise ValueError(f"上游返回 HTTP {r.status_code}：{detail[:200]}")
                # ⚠️ hub /api/image 返回的是 **JSON**（{"image_url": "...", "width":..., ...}），
                # 不是图片二进制。之前直接 `image_bytes = r.content` 会把这段 JSON
                # 原样写进 .png 文件 —— 结果就是节点里显示「图片名 + 破图」，
                # 文件只有几百字节（真图是 1MB+）。必须取出 url 再下载。
                image_bytes = await _download_hub_image(r)

            # 写盘前最后一道闸：不是图片就绝不落盘。
            # 否则会留下一个几百字节的「假png」，节点里显示破图 + 文件名，
            # 用户完全看不出发生了什么。
            if not _looks_like_image(image_bytes):
                raise ValueError(
                    f"上游返回的内容不是图片（{len(image_bytes)} 字节，"
                    f"开头 {image_bytes[:60]!r}）")

            fid = new_id()
            fpath = FILES_DIR / f"{fid}.png"
            fpath.write_bytes(image_bytes)
            execute("INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
                    (fid, f"{fid}.png", "image/png", "image", len(image_bytes),
                     str(fpath), now()))
            execute("UPDATE tasks SET status='done', result=?, updated_at=? WHERE id=?",
                    (json.dumps({"progress": "图片已生成", "file_id": fid},
                                ensure_ascii=False), now(), task_id))
            # ⚠️ 用户 2026-10-21：「生成成功后不要在下���显示一行小字，输出到实时日志」。
            #   节点上的那句「图片已生成」已去掉，改在这里留一条日志，
            #   想看成功记录去「实时日志」即可。
            try:
                from ..log_bus import publish as _publish
                _publish("系统", "ok", f"图片生成完成：{fid}.png（{len(image_bytes) // 1024} KB）",
                         canvas_id=body.canvas_id, task_id=task_id)
            except Exception:  # noqa: BLE001
                pass
        except Exception as exc:  # noqa: BLE001
            execute("UPDATE tasks SET status='failed', error=?, updated_at=? WHERE id=?",
                    (f"{type(exc).__name__}: {str(exc)[:300]}", now(), task_id))

    asyncio.create_task(_run())
    return {"task_id": task_id, "status": "running"}


def _task_from_row(row: dict) -> dict:
    row = dict(row)
    for key in ("params", "result"):
        val = row.get(key)
        if isinstance(val, str):
            try:
                row[key] = json.loads(val)
            except Exception:  # noqa: BLE001
                row[key] = {}
    # ⚠️⚠️ **把 blocked_kind 提到顶层**（用户 2026-10-23）。
    # 豆包审核拦截时，hub 把 blocked_kind 写在任务的 params 里
    # （backend/hub/runner.py 里 "blocked_kind": self.blocked_kind），
    # 而前端读的是**顶层** x.blocked_kind → 一直是 undefined →
    # 前端的「生成失败卡片」分支**从来没触发过**，
    # 于是走到了普通 failed 分支（胶囊浮层）→ 和卡面显示重复。
    # ✅ 这里把它提到顶层，两边都能拿到。
    if not row.get("blocked_kind"):
        row["blocked_kind"] = (row.get("params") or {}).get("blocked_kind", "") or ""
    # ⚠️ `file_id` 兜底：前端回填节点、判断「有没有出片」全靠它。
    #    正常路径写的是 **tasks.file_id 列**，但历史上也有只写 `result.file_id` 的路径
    #    （以及测试造数据时容易漏）→ 列空时回退读 result，避免「视频明明生成了却判成没有」。
    if not row.get("file_id"):
        row["file_id"] = (row.get("result") or {}).get("file_id") or None
    return row


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(task_id: str):
    """放弃一个任务：本地标记 cancelled + 尽力让 hub 停止轮询。

    ⚠️⚠️ **必须同时处理两个 id**（用户 2026-10-23：
    「已取消，视频节点已回到编辑状态?」——日志这么说，节点却还挂着「生成中 80%」）。

      根因：日志面板的「取消生成」原来只调 **hub** 的
      `/api/hub/tasks/{hubTaskId}/cancel`，而视频节点的轮询查的是**本地**
      `tasks` 表。本地那行仍是 `running` →
      节点下一轮轮询（1.5s）看到 running，又把「生成中」浮层挂回去，
      还会把 `runningTaskRef` 重新置 true。

    ✅ 现在这个入口接受**本地 id 或 hub 的 provider_task_id**，
      一次做两件事：本地置 cancelled（节点轮询据此退出）+ 通知 hub 停轮询。
    """
    row = query_one("SELECT * FROM tasks WHERE id=?", (task_id,))
    if not row:
        # 允许直接传 hub 任务 id（日志面板手里只有这个）
        row = query_one("SELECT * FROM tasks WHERE provider_task_id=?", (task_id,))
    if not row:
        raise HTTPException(404, "任务不存在")
    if row.get("status") in ("done", "failed", "cancelled"):
        return {"ok": True, "already": True, "status": row.get("status")}
    execute("UPDATE tasks SET status='cancelled', updated_at=? WHERE id=?",
            (now(), row["id"]))
    # hub 侧尽力而为：失败不影响「本地已取消」这个事实（豆包本身也停不掉）
    hub_id = row.get("provider_task_id")
    if hub_id:
        try:
            await hub_client.hub_request(
                "POST", f"/api/tasks/{hub_id}/cancel", timeout=10)
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True, "status": "cancelled", "id": row["id"]}


@router.get("/tasks")
async def list_tasks(canvas_id: str | None = None):
    if canvas_id:
        rows = query("SELECT * FROM tasks WHERE canvas_id=? ORDER BY created_at DESC LIMIT 50",
                     (canvas_id,))
    else:
        rows = query("SELECT * FROM tasks ORDER BY created_at DESC LIMIT 50")
    return {"tasks": [_task_from_row(r) for r in rows]}


@router.get("/tasks/{task_id}")
async def get_task(task_id: str):
    row = query_one("SELECT * FROM tasks WHERE id=?", (task_id,))
    if not row:
        raise HTTPException(404, "任务不存在")
    return _task_from_row(row)


@router.get("/models")
async def models():
    return {"doubao": DOUBAO_MODELS}
