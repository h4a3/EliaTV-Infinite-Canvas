# -*- coding: utf-8 -*-
"""豆包 hub 代理：账号管理、任务列表、日志 SSE 全部转发给 E:\\doudoudoubao\\hub。"""
from __future__ import annotations

import logging
from pathlib import Path

import httpx
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..db import FILES_DIR, execute, new_id, now, query, query_one, resolve_file_path
from ..hub_client import HubUnavailable, hub_base, hub_request

from .. import custom_models

router = APIRouter(prefix="/api/hub", tags=["hub"])


class DoubaoVisionMultiIn(BaseModel):
    file_ids: list[str]
    prompt: str = "请基于这些参考图，按照指令产出内容。"


class DoubaoVisionIn(BaseModel):
    file_id: str
    prompt: str = "请仔细识别这张图片，反推出可直接用于 AI 文生图/文生视频的中文提示词，只输出提示词本身。"


class DoubaoImageIn(BaseModel):
    prompt: str
    ratio: str = "16:9"
    model: str = "doubao-seedream-5-0-lite"
    ref_file_id: str | None = None                 # 兼容：单张参考图
    ref_file_ids: list[str] | None = None          # 多张参考图（Seedream 4/4.5/5 系列）
    # ── 生图参数组（对齐 LibTV 的五组：画质 / 清晰度 / 背景 / 数量）──
    # 当前豆包通道只消费 ratio；其余先收下并存进 meta，等对接别的 API 时直接可用。
    quality: str | None = None                     # 低/标准/高/超高/极致画质
    clarity: str | None = None                     # 1K / 2K / 4K
    background: str | None = None                  # 自动 / 保留背景 / 透明背景
    count: int | None = None                       # 生成数量 1 / 2 / 4


def _hub_exc(exc: Exception) -> HTTPException:
    if isinstance(exc, HubUnavailable):
        return HTTPException(503, str(exc))
    return HTTPException(502, f"hub 请求失败: {exc}")


@router.post("/vision_multi")
async def hub_vision_multi(body: DoubaoVisionMultiIn):
    """多图识图：多张参考图 + 指令 → 豆包一次产出结果（画布生成提示词链路）。"""
    if not body.file_ids:
        raise HTTPException(400, "至少需要一张参考图")
    files = []
    for fid in body.file_ids:
        row = query_one("SELECT * FROM files WHERE id=?", (fid,))
        if not row:
            raise HTTPException(404, f"参考图不存在: {fid}")
        p = resolve_file_path(row["path"])
        data = p.read_bytes()
        mime = row["mime"] or "image/png"
        # 大图先压缩：豆包 TOS 上传对大文件偶发 Empty Body，压缩后成功率高
        if len(data) > 60 * 1024:
            try:
                from PIL import Image
                import io as _io
                im = Image.open(_io.BytesIO(data))
                im.thumbnail((1280, 1280))
                buf = _io.BytesIO()
                im.convert("RGB").save(buf, "JPEG", quality=85)
                small = buf.getvalue()
                if len(small) < len(data):
                    data, mime = small, "image/jpeg"
            except Exception:
                pass  # 压缩失败用原图
        files.append(("images", (p.name, data, mime)))
    try:
        r = await hub_request("POST", "/api/vision_multi",
                              data={"prompt": body.prompt}, files=files, timeout=300)
        if r.status_code != 200:
            try:
                detail = str((r.json() or {}).get("detail") or "")
            except Exception:
                detail = r.text[:200]
            raise HTTPException(502, f"豆包多图识图失败（hub {r.status_code}）：{detail}")
        return r.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise _hub_exc(exc)


@router.post("/vision")
async def hub_vision(body: DoubaoVisionIn):
    """豆包识图：读取本地图片文件，转发到豆包 hub /api/vision 生成提示词。"""
    row = query_one("SELECT * FROM files WHERE id=?", (body.file_id,))
    if not row:
        raise HTTPException(404, "图片不存在")
    image_bytes = resolve_file_path(row["path"]).read_bytes()
    filename = resolve_file_path(row["path"]).name
    try:
        r = await hub_request(
            "POST", "/api/vision",
            data={"prompt": body.prompt},
            files={"image": (filename, image_bytes, row["mime"] or "image/png")},
            timeout=180,
        )
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


def _remove_doubao_watermark(data: bytes) -> bytes:
    """轻量去除豆包图片右下角水印（OpenCV inpaint）。失败时返回原图。"""
    try:
        import cv2
        import numpy as np
        arr = np.frombuffer(data, np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return data
        h, w = img.shape[:2]
        # 水印通常在右下角，这里覆盖右下角约 18% x 10% 区域
        x0 = int(w * 0.82)
        y0 = int(h * 0.90)
        mask = np.zeros((h, w), np.uint8)
        mask[y0:h, x0:w] = 255
        result = cv2.inpaint(img, mask, 3, cv2.INPAINT_TELEA)
        ok, buf = cv2.imencode(".png", result)
        if not ok:
            return data
        return buf.tobytes()
    except Exception:
        return data


@router.post("/image")
async def hub_image(body: DoubaoImageIn):
    """豆包 Seedream 生图：调用 hub 生成图片，下载后保存到本地 files 并返回 file_id。

    传 ref_file_id 时，以该本地图片作为参考图（图生图），
    用画布图片节点里已有的图片继续生成。
    豆包返回「当前服务访问频繁」(710022002) 时会自动退避重试。
    """
    form = {
        "prompt": body.prompt, "ratio": body.ratio, "model": body.model,
        # ⚠️ 参数组以前只收下就扔了（注释都写着「其余先收下并存进 meta」），
        # 用户反馈「胶囊选了没生效」。现在**原样透传给 hub**，
        # hub 侧把画质/清晰度/背景写进发给豆包的提示词（豆包按文本读参数）。
        "quality": body.quality or "",
        "clarity": body.clarity or "",
        "background": body.background or "",
        "count": str(max(1, min(4, int(body.count or 1)))),
    }
    # 参考图：优先多张 ref_file_ids，兼容旧的单张 ref_file_id
    ids = [i for i in (body.ref_file_ids or []) if i]
    if not ids and body.ref_file_id:
        ids = [body.ref_file_id]

    # ── 外接模型分支：模型标识带 custom: 前缀就走用户自己的 API ──────────
    if custom_models.is_custom(body.model):
        cfg = custom_models.find(body.model)
        if not cfg:
            raise HTTPException(404, "外接模型不存在，请到「设置 → 模型与账号」检查")
        ref_bytes = []
        for fid in ids:
            row = query_one("SELECT * FROM files WHERE id=?", (fid,))
            if not row:
                raise HTTPException(404, f"参考图不存在: {fid}")
            ref_bytes.append(resolve_file_path(row["path"]).read_bytes())
        try:
            image_bytes = await custom_models.generate_image(
                cfg, body.prompt, body.ratio, ref_bytes or None
            )
        except Exception as exc:  # noqa: BLE001
            # 详细原因写进日志，前端只看到摘要便于排查
            try:
                import traceback, logging
                logging.error(
                    f"外接模型生图失败 · {cfg.get('name') or cfg.get('model')} · "
                    f"{cfg.get('base_url')} · key={'有' if cfg.get('api_key') else '无'}\n"
                    + traceback.format_exc()[:800],
                    account_id=f"custom:{cfg.get('id')}",
                )
            except Exception:  # noqa: BLE001
                pass
            raise HTTPException(502, f"外接模型生图失败（{cfg.get('name') or cfg.get('model')}）："
                                     f"{type(exc).__name__}: {str(exc)[:300]}") from exc
        fid = new_id()
        path = FILES_DIR / f"{fid}.png"
        path.write_bytes(image_bytes)
        ts = now()
        execute(
            "INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
            (fid, f"{cfg.get('model') or 'custom'}_{fid}.png", "image/png", "image",
             len(image_bytes), str(path), ts),
        )
        return {"file_id": fid, "name": f"{fid}.png", "size": len(image_bytes)}

    files = None
    if ids:
        files = []
        for fid in ids:
            row = query_one("SELECT * FROM files WHERE id=?", (fid,))
            if not row:
                raise HTTPException(404, f"参考图不存在: {fid}")
            p = resolve_file_path(row["path"])
            # 同名重复字段 → hub 侧用 List[UploadFile] 接收（多张参考图）
            files.append(("ref_images", (p.name, p.read_bytes(), row["mime"] or "image/png")))

    data = None
    # 重试/降级统一交给 hub 处理（它知道 豆包 的错误码），这里只做一次调用；
    # 超时放宽到 600s，因为 hub 内部可能有 3 次重试 + 降级重试。
    try:
        r = await hub_request("POST", "/api/image", data=form, files=files, timeout=600)
    except Exception as exc:
        raise _hub_exc(exc)
    if r.status_code != 200:
        last_err = ""
        try:
            last_err = str((r.json() or {}).get("detail") or "")
        except Exception:
            last_err = ""
        last_err = last_err or r.text[:300]
        logging.error("豆包生图失败 | hub %s | account=%s | %s",
                      r.status_code, acc.get("id"), last_err[:300])
        raise HTTPException(502, f"豆包生图失败（hub {r.status_code}）：{last_err}")
    data = r.json()
    image_url = data.get("image_url")
    if not image_url:
        logging.error("豆包生图未返回图片地址 | account=%s | 响应=%s",
                      acc.get("id"), str(data)[:300])
        raise HTTPException(502, "豆包生图未返回图片地址（可能被风控拦截，请稍后重试，或精简提示词/更换参考图）")
    try:
        async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
            resp = await client.get(image_url)
            resp.raise_for_status()
            image_bytes = resp.content
    except Exception as exc:
        raise HTTPException(502, f"下载生成图片失败: {exc}")

    image_bytes = _remove_doubao_watermark(image_bytes)

    fid = new_id()
    path = FILES_DIR / f"{fid}.png"
    path.write_bytes(image_bytes)
    ts = now()
    execute(
        "INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
        (fid, f"seedream_{fid}.png", "image/png", "image", len(image_bytes), str(path), ts),
    )
    return {"file_id": fid, "name": f"seedream_{fid}.png", "size": len(image_bytes)}


@router.get("/state")
async def state():
    try:
        r = await hub_request("GET", "/api/state")
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


async def _read_nickname(request: Request) -> str:
    """读取 nickname，兼容 query string 与 form-data 两种传法。

    前端 `api.post` 走 JSON 请求头，字段挂在 query 上；hub 侧要求 form-data，
    这里统一取值后以 form 转发给 hub，避免备注名被静默丢弃。
    """
    nickname = request.query_params.get("nickname", "")
    if not nickname:
        try:
            form = await request.form()
            nickname = str(form.get("nickname", "") or "")
        except Exception:  # noqa: BLE001  非表单请求体
            nickname = ""
    return nickname


@router.post("/accounts/qr/start")
async def qr_start(request: Request):
    nickname = await _read_nickname(request)
    try:
        r = await hub_request("POST", "/api/accounts/qr/start",
                              data={"nickname": nickname}, timeout=120)
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


@router.get("/accounts/qr/status")
async def qr_status():
    try:
        r = await hub_request("GET", "/api/accounts/qr/status")
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


@router.post("/accounts/qr/cancel")
async def qr_cancel():
    try:
        r = await hub_request("POST", "/api/accounts/qr/cancel")
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


@router.get("/task/{task_id}")
async def get_task(task_id: str):
    """按 id 精确查一个 hub 任务（`/api/tasks` 只返回最近 30 条，会漏）。"""
    try:
        r = await hub_request("GET", f"/api/task/{task_id}")
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


@router.post("/tasks/{task_id}/open_confirm")
async def open_task_confirm(task_id: str):
    """打开豆包会话网页，让用户回复「确认 / 开始生成」。

    ⚠️ 用户 2026-10-18：原来自动弹窗只试一次，实测 chrome 进程起来了
       但**窗口没出现** → 用户根本没看到，任务一直卡到超时。
       这一步改成用户主动触发，错过还能再点。
    """
    try:
        r = await hub_request("POST", f"/api/tasks/{task_id}/open_confirm")
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


@router.post("/tasks/{task_id}/cancel")
async def cancel_hub_task(task_id: str):
    """「视频日志」卡片上的「取消生成」。

    ⚠️⚠️ 必须**两边都取消**（用户 2026-10-21）：
      · hub 侧：停掉轮询、放掉账号占用（否则任务还在后台空转）；
      · 本地 tasks 表：标记 cancelled —— 视频节点每 1.5s 轮询本地任务，
        只有这里变成 cancelled，节点才会**退回编辑状态**。
    只做一边的话，要么后台继续烧队列，要么节点一直卡在「生成中」。
    """
    hub_ok = False
    try:
        r = await hub_request("POST", f"/api/tasks/{task_id}/cancel")
        hub_ok = bool(r.json().get("ok"))
    except Exception:  # noqa: BLE001
        hub_ok = False
    # 同步本地任务（provider_task_id 存的就是 hub 任务 id）
    local = query("SELECT id FROM tasks WHERE provider_task_id=? "
                  "AND status IN ('queued','running')", (task_id,))
    for row in local:
        execute("UPDATE tasks SET status='cancelled', updated_at=? WHERE id=?",
                (now(), row["id"]))
    return {"ok": True, "hub": hub_ok, "cancelled": len(local)}


@router.post("/tasks/{task_id}/confirm_params")
async def confirm_task_params(task_id: str, request: Request):
    """「核对参数并提交」：把豆包发来的参数确认清单 + 确认语发回豆包。

    用户 2026-10-21：视频日志里那条参数清单下方放一个按钮，
    点它 = 模拟真实用户回复了「确认，按上述参数生成」→ 豆包开始生成。
    body（可选）：{"text": "..."} —— 用户在输入框里补的备注，会代替默认确认语。
    """
    try:
        payload = {}
        try:
            payload = await request.json()
        except Exception:  # noqa: BLE001
            payload = {}
        r = await hub_request("POST", f"/api/tasks/{task_id}/confirm_params",
                              json=payload or {})
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


@router.post("/accounts/{account_id}/toggle")
async def account_toggle(account_id: str):
    try:
        r = await hub_request("POST", f"/api/accounts/{account_id}/toggle")
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


@router.post("/accounts/{account_id}/reset")
async def account_reset(account_id: str):
    """解除账号冷却（账号池里的「解除冷却」按钮）。

    ⚠️⚠️ 用户 2026-10-24 QA 发现：这个按钮**点了没反应**。
    前端调的是 `/api/hub/accounts/{id}/reset`，但工作台这层**从来没写过这条代理**，
    而 hub 子应用里是有的（`/hub/api/accounts/{id}/reset`）→
    请求落到静态挂载 → **405 Method Not Allowed**。
    同批还漏了 `refresh-nicknames`（见下一个函数）。
    """
    try:
        r = await hub_request("POST", f"/api/accounts/{account_id}/reset")
        return r.json()
    except Exception as exc:  # noqa: BLE001
        raise _hub_exc(exc)


@router.post("/accounts/refresh-nicknames")
async def accounts_refresh_nicknames():
    """刷新所有账号昵称（账号池里的「刷新昵称」按钮）。

    ⚠️ 路由**必须放在 `/accounts/{account_id}/xxx` 之前**吗？不必 ——
       这里的路径是 `/accounts/refresh-nicknames`（没有第 2 段），
       不会和 `/accounts/{account_id}/reset` 冲突。
    ⚠️ 前端调的就是这个路径，以前同样 405（漏了代理）。
    """
    try:
        r = await hub_request("POST", "/api/accounts/refresh-nicknames")
        return r.json()
    except Exception as exc:  # noqa: BLE001
        raise _hub_exc(exc)


@router.post("/accounts/{account_id}/rename")
async def account_rename(account_id: str, request: Request):
    nickname = await _read_nickname(request)
    if not nickname:
        raise HTTPException(400, "缺少 nickname 参数")
    try:
        r = await hub_request("POST", f"/api/accounts/{account_id}/rename",
                              data={"nickname": nickname})
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


@router.delete("/accounts/{account_id}")
async def account_delete(account_id: str):
    try:
        r = await hub_request("DELETE", f"/api/accounts/{account_id}")
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


@router.get("/tasks")
async def hub_tasks():
    try:
        r = await hub_request("GET", "/api/tasks")
        return r.json()
    except Exception as exc:
        raise _hub_exc(exc)


@router.get("/events")
async def hub_events():
    async def stream():
        async with httpx.AsyncClient(base_url=hub_base(), timeout=None) as client:
            async with client.stream("GET", "/api/events") as resp:
                async for chunk in resp.aiter_bytes():
                    yield chunk

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})
