# -*- coding: utf-8 -*-
"""豆包视频工作台 Web 服务。

启动：  正常情况下**不用单独启动** —— 由主服务 `backend.app` 进程内挂载。
访问：  http://127.0.0.1:8100/hub（合并模式，唯一端口 8100）
        仅「挂载失败、退回独立进程」时才会自己监听一个端口
        （由环境变量 DOUBAO_HUB_PORT 指定，默认 8100）。
"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
import uuid
from pathlib import Path

# 依赖路径统一从 config 取（源码已并入本仓库，不能再按 parent.parent 推）
from hub.config import DOUBAO2API_DIR, NOMARK_DIR  # noqa: E402
from typing import List, Optional

# 依赖的两个基座目录（doubao2api / doubao-nomark）**留在数据目录**，
# 路径统一从 config 取 —— 原来这里硬编码 `parent.parent / "doubao2api"`，
# 源码并进本仓库后会指向 backend/doubao2api（不存在）→ ImportError。
# append 而非 insert(0)：插到最前会顶掉本仓库自己的包。

for _dep in (DOUBAO2API_DIR, NOMARK_DIR):
    if _dep.is_dir() and str(_dep) not in sys.path:
        sys.path.append(str(_dep))

from doubao2api.client import DoubaoChatClient  # noqa: E402

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .account_pool import AccountPool
from .config import (
    DURATION_CHOICES,

    MAX_IMAGE_ATTACHMENTS,
    MAX_REF_IMAGES_WITH_VIDEO,
    OUTPUT_DIR,
    RATIO_CHOICES,
    REF_ROLES,
    TMP_DIR,
    VIDEO_MODEL_CHOICES,
    WEB_HOST,
    WEB_PORT,
    session_file,
)
from .logs import log_hub, sse_format
from .qrlogin import QRLoginManager
from .runner import TaskRunner

def _as_png(data: bytes, filename: str = "") -> tuple[bytes, str]:
    """参考图统一转成 PNG 再上传（用户 2026-11-12）。

    ⚠️ 豆包上传接口只认 png/jpg，**webp 会被拒**
       （code 671010000 'params invalid'，或审核直接判失败）。
       参考图来源很杂：图鉴的 webp、用户拖进来的 webp/gif、截图 png……
       所以在**进上传接口之前**统一转一遍，避免到上游才炸。

    返回 (字节, 文件名)。已经是 png/jpg 的原样返回（不重编码，省 CPU）。
    """
    head = data[:8]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, "ref.png"
    if head.startswith(b"\xff\xd8\xff"):
        return data, "ref.jpg"
    try:
        import io as _io
        from PIL import Image
        im = Image.open(_io.BytesIO(data))
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")          # 带透明通道的转成 RGB（豆包不吃 RGBA）
        buf = _io.BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue(), "ref.png"
    except Exception:  # noqa: BLE001
        # 转不了就原样抛给上游，让它给更准确的原因
        return data, (filename.rsplit(".", 1)[-1] if "." in filename else "png")


app = FastAPI(title="豆包视频工作台", version="0.1.0")

pool = AccountPool()
qr_manager = QRLoginManager(pool)
runner = TaskRunner(pool)

STATIC_DIR = Path(__file__).resolve().parent / "static"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


@app.on_event("startup")
async def _startup() -> None:
    log_hub.bind_loop(asyncio.get_running_loop())
    # ⚠️ 地址要说**真实可访问的那个**：合并进主进程后，hub 自己并不监听端口，
    #   真正能打开的是 `主服务地址/hub`（由 backend/app.py 注入 SERVED_AT）。
    #   之前这里写死 `http://127.0.0.1:8000`，用户看到就以为还有程序在跑 8000
    #   （2026-10-21 明确指出这行是"残余"）。
    _served_at = globals().get("SERVED_AT") or f"http://{WEB_HOST}:{WEB_PORT}"
    log_hub.ok(f"豆包视频工作台已启动 → {_served_at}")
    log_hub.log("提示：先在「账号管理」扫码登录豆包账号，再提交生成任务", level="info")


# ---------------------------------------------------------------------------
# 页面
# ---------------------------------------------------------------------------

@app.get("/")
async def index():
    return RedirectResponse("/app/")


@app.get("/app/")
async def app_page():
    return FileResponse(STATIC_DIR / "index.html")


# ---------------------------------------------------------------------------
# 账号管理
# ---------------------------------------------------------------------------

@app.get("/api/state")
async def api_state():
    return {
        "accounts": pool.snapshot(),
        "tasks": runner.public_tasks(),
        "qr": qr_manager.snapshot(),
        "ffmpeg": shutil.which("ffmpeg") is not None,
    }


@app.post("/api/accounts/qr/start")
async def qr_start(nickname: str = Form("")):
    try:
        result = qr_manager.start(nickname=nickname)
    except Exception as exc:
        log_hub.error(f"启动扫码登录异常: {exc}")
        raise HTTPException(500, f"启动扫码登录失败: {exc}") from exc
    if not result.get("ok"):
        raise HTTPException(400, result["error"])
    return result


def _load_local_import():
    """加载「本机账号导入」模块。

    ⚠️ 为什么放在 **hub 包内**（`backend/hub/local_import.py`）而不是 `backend/` 下：
       hub 有两种加载方式（用户 2026-11-17 踩到）：
         · `backend.hub.server`（正常包内导入）→ `from .. import xxx` 可用
         · 顶层 `hub.server`（进程内挂载的回退路径）→ `..` 越界
           （attempted relative import beyond top-level package），
           且 `sys.path` 里没有 `backend/`，`import xxx` 也找不到。
       ✅ 放在同一个包里、用**同级导入**，两种加载方式都成立。
    """
    # ⚠️ 直接返回模块对象。**不要**用 `class _M: scan = staticmethod(scan)` 包装 ——
    #   类体是独立作用域，看不到函数里的局部变量 scan → `name 'scan' is not defined`（踩过）。
    from . import local_import
    return local_import


@app.get("/api/accounts/local-sources")
async def accounts_local_sources():
    """列出本机可导入的豆包账号来源（客户端 / 浏览器）。

    用户 2026-11-17：「添加多同步桌面端的豆包账号，和工作版豆包的账号，自动识别路径」。
    ⚠️ 只**扫描**不导入，前端先列出来给用户看（含「未登录」「客户端在运行」等原因）。
    """
    try:
        _dl = _load_local_import()
        return _dl.scan()
    except Exception as exc:  # noqa: BLE001
        log_hub.error(f"扫描本机豆包账号失败: {exc}")
        raise HTTPException(500, f"扫描失败：{exc}") from exc


@app.post("/api/accounts/import-local")
async def accounts_import_local(body: dict = Body(default=None)):
    """把本机已登录的豆包账号导入账号池（免扫码）。

    body: {"paths": ["C:/Users/x/AppData/Local/DoubaoWork/User Data/Default"]}  不传=全部可用
    """
    try:
        _dl = _load_local_import()
        from .config import session_file as _sf
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"加载导入模块失败：{exc}") from exc
    only = None
    if body and isinstance(body.get("paths"), list):
        only = [str(x) for x in body["paths"]]
    try:
        res = _dl.import_all(pool, lambda aid: str(_sf(aid)), only=only)
    except Exception as exc:  # noqa: BLE001
        log_hub.error(f"导入本机豆包账号失败: {exc}")
        raise HTTPException(500, f"导入失败：{exc}") from exc
    for r in res.get("results") or []:
        if r.get("ok"):
            log_hub.step(f"已从本机导入账号 {r['account_id']}（{r['name']}，{r['cookie_count']} 条 cookie）")
        else:
            log_hub.warn(f"导入 {r.get('name')} 失败：{r.get('error')}")
    return res


@app.get("/api/accounts/qr/status")
async def qr_status():
    return qr_manager.snapshot()


@app.post("/api/accounts/qr/cancel")
async def qr_cancel():
    try:
        return qr_manager.cancel()
    except Exception as exc:
        log_hub.error(f"取消扫码登录异常: {exc}")
        raise HTTPException(500, f"取消失败: {exc}") from exc


@app.post("/api/accounts/{account_id}/toggle")
async def account_toggle(account_id: str):
    acc = pool.get(account_id)
    if not acc:
        raise HTTPException(404, "账号不存在")
    from .account_pool import STATUS_ACTIVE, STATUS_DISABLED
    new_status = STATUS_DISABLED if acc.status == STATUS_ACTIVE else STATUS_ACTIVE
    pool.set_status(account_id, new_status)
    log_hub.log(f"账号 {account_id} 已{'启用' if new_status == STATUS_ACTIVE else '停用'}", level="info")
    return {"ok": True, "status": new_status}


@app.post("/api/accounts/{account_id}/reset")
async def account_reset(account_id: str):
    """解除冷却/隔离（人工复位）。

    ⚠️ 用途：像「限流被误判成风控」这种情况，账号本身是好的，
       但隔离要等 2 小时才自动解除，这段时间用户只能干等。
       这里给一个明确的复位入口（也会顺手把连续失败次数清零）。
    """
    acc = pool.get(account_id)
    if not acc:
        raise HTTPException(404, "账号不存在")
    from .account_pool import STATUS_ACTIVE
    pool.set_status(account_id, STATUS_ACTIVE)
    with pool._lock:                       # noqa: SLF001 — 就该走内部字段复位
        acc.cooldown_until = ""
        acc.cooldown_reason = ""
        acc.consecutive_failures = 0
        pool._save()
    log_hub.ok(f"账号 {account_id} 已解除冷却/隔离，恢复可用（失败计数已清零）")
    return {"ok": True, "status": STATUS_ACTIVE}


@app.post("/api/accounts/refresh-nicknames")
async def account_refresh_nicknames():
    """批量自动识别昵称：对每个已有会话的账号调豆包取 screen_name。

    豆包该接口只在浏览器上下文可用，所以每个账号约十几秒；放线程池里并发跑，
    不阻塞事件循环。识别失败不影响账号本身。
    """
    from .nickname import fetch_nickname_by_session_file

    todo = [a for a in pool.snapshot() if a.get("logged_in")]
    if not todo:
        return {"ok": True, "updated": 0, "message": "没有已登录的账号"}

    def _one(aid: str) -> tuple[str, str]:
        name = fetch_nickname_by_session_file(str(session_file(aid)))
        if name:
            pool.rename(aid, name)
        return aid, name

    loop = asyncio.get_running_loop()
    results = await asyncio.gather(
        *(loop.run_in_executor(None, _one, a["id"]) for a in todo),
        return_exceptions=True,
    )
    updated = []
    for r in results:
        if isinstance(r, tuple) and r[1]:
            updated.append({"id": r[0], "nickname": r[1]})
    log_hub.ok(f"批量识别昵称：{len(updated)}/{len(todo)} 个成功")
    return {"ok": True, "updated": len(updated), "accounts": updated}


@app.delete("/api/accounts/{account_id}")
async def account_delete(account_id: str):
    acc = pool.get(account_id)
    if not acc:
        raise HTTPException(404, "账号不存在")
    pool.remove_account(account_id)
    sf = session_file(account_id)
    if sf.exists():
        sf.unlink()
    log_hub.warn(f"账号 {account_id} 已删除（含会话文件）", account_id=account_id)
    return {"ok": True}


@app.post("/api/accounts/{account_id}/rename")
async def account_rename(account_id: str, nickname: str = Form(...)):
    if not pool.rename(account_id, nickname):
        raise HTTPException(404, "账号不存在或昵称为空")
    return {"ok": True}


# ---------------------------------------------------------------------------
# 生成任务
# ---------------------------------------------------------------------------

ALLOWED_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_VIDEO_EXT = {".mp4", ".mov", ".webm", ".avi"}


def _save_upload(upload: UploadFile, dest_dir: Path, allowed_ext: set) -> Path:
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in allowed_ext:
        raise HTTPException(400, f"不支持的文件类型 {suffix}，允许：{sorted(allowed_ext)}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{uuid.uuid4().hex[:8]}{suffix}"
    with open(dest, "wb") as f:
        while chunk := upload.file.read(1 << 20):
            f.write(chunk)
    return dest


@app.post("/api/generate")
async def api_generate(
    prompt: str = Form(...),
    # ⚠️ 画布归属：写「视频日志」时直接用（用户 2026-10-23：日志没输出）
    canvas_id: str = Form(""),
    duration: int = Form(5),
    ratio: str = Form("16:9"),
    model: str = Form("seedance_v2.0"),
    mode: str = Form("image"),
    ref_images: Optional[List[UploadFile]] = File(default=None),
    ref_image: Optional[UploadFile] = File(None),  # 兼容旧版单图字段
    ref_roles: str = Form("[]"),
    import_video: Optional[UploadFile] = File(None),
    auto_confirm: str = Form("true"),
    auto_declare: str = Form("true"),
    # ── 节点参数胶囊里的其余参数 ──────────────────────────────────
    # **胶囊上选的是什么，就原样往下传**，不许在这里丢。
    # 清晰度/音频会写进发给豆包的文本（豆包按文本读参数）；数量只记录。
    clarity: str = Form(""),
    audio: str = Form("true"),
    count: int = Form(1),
):
    auto_confirm_bool = str(auto_confirm).strip().lower() not in ("0", "false", "no", "off")
    auto_declare_bool = str(auto_declare).strip().lower() not in ("0", "false", "no", "off")
    audio_bool = str(audio).strip().lower() not in ("0", "false", "no", "off", "")
    prompt = prompt.strip()
    if not prompt:
        raise HTTPException(400, "提示词不能为空")
    # 时长统一 4-30 秒，不再按模型分档（与前端滑块一致）
    if duration not in DURATION_CHOICES:
        raise HTTPException(400, f"时长仅支持 {min(DURATION_CHOICES)}-{max(DURATION_CHOICES)} 秒")
    if ratio not in RATIO_CHOICES:
        raise HTTPException(400, f"比例仅支持 {' / '.join(RATIO_CHOICES)}")
    if model not in VIDEO_MODEL_CHOICES:
        raise HTTPException(400, f"不支持的视频模型，可选：{list(VIDEO_MODEL_CHOICES)}")
    if mode not in ("image", "video"):
        raise HTTPException(400, "mode 仅支持 image / video")

    # 参考图：支持多张（新字段 ref_images），也兼容旧的单图 ref_image
    uploads: List[UploadFile] = [u for u in (ref_images or []) if u and u.filename]
    if ref_image and ref_image.filename:
        uploads.append(ref_image)
    try:
        roles: List[str] = json.loads(ref_roles or "[]")
        if not isinstance(roles, list):
            roles = []
    except json.JSONDecodeError:
        roles = []
    roles = [r if r in REF_ROLES else "参考图" for r in roles]

    if len(uploads) > MAX_IMAGE_ATTACHMENTS:
        raise HTTPException(400, f"参考图最多 {MAX_IMAGE_ATTACHMENTS} 张")
    if mode == "video":
        if len(uploads) > MAX_REF_IMAGES_WITH_VIDEO:
            raise HTTPException(
                400,
                f"导入视频会再抽取最多 3 帧作为参考，"
                f"参考图最多只能 {MAX_REF_IMAGES_WITH_VIDEO} 张（合计 ≤{MAX_IMAGE_ATTACHMENTS}）",
            )

    if mode == "video" and not (import_video and import_video.filename):
        raise HTTPException(400, "视频参考模式需要上传一个视频文件")

    ref_paths = [_save_upload(u, TMP_DIR, ALLOWED_IMAGE_EXT) for u in uploads]
    video_path = _save_upload(import_video, TMP_DIR, ALLOWED_VIDEO_EXT) if import_video and import_video.filename else None

    # ⚠️⚠️ **所有账号都被风控隔离 → 立刻拒绝**（用户 2026-10-23：
    #   「确认豆包所有账号处于风控隔离直接提示，不要继续生成等待了」）。
    #   隔离期长达数小时，排队等下去毫无意义 —— 用户只会看到
    #   「排队中，等待可用账号…」一直转。这里直接给出可行动的提示。
    _all_q, _recover_in = pool.all_quarantined()
    if _all_q:
        _mins = max(1, int(round(_recover_in / 60.0)))
        raise HTTPException(503, (
            f"所有豆包账号都处于风控隔离中（最早约 {_mins} 分钟后自动恢复），"
            f"已停止本次生成以免长时间空等。"
            f"建议：① 到「账号池」再登录一个豆包账号（可并行生成）；② 稍后重试。"
        ))

    task = await runner.submit(
        prompt=prompt,
        canvas_id=canvas_id or "",
        duration=duration,
        ratio=ratio,
        model=model,
        mode=mode,
        auto_confirm=auto_confirm_bool,
        auto_declare=auto_declare_bool,
        ref_image_paths=ref_paths,
        ref_roles=roles,
        import_video_path=video_path,
        # 胶囊参数原样透传（清晰度/音频写进豆包文本，数量只记录）
        extra={"clarity": (clarity or "").strip(), "audio": audio_bool,
               "count": max(1, min(4, int(count or 1)))},
    )
    return {"ok": True, "task_id": task.id, "ref_image_count": len(ref_paths), "auto_confirm": auto_confirm_bool, "auto_declare": auto_declare_bool, "model": model, "params": {"duration": duration, "ratio": ratio, "clarity": clarity, "audio": audio_bool, "count": count}}


@app.post("/api/vision_multi")
async def api_vision_multi(prompt: str = Form(...), images: List[UploadFile] = File(...)):
    """多图识图：把多张参考图 + 一段指令一起交给豆包，直接产出结果文本。

    画布的「生成提示词」链路用这个：图 → 指令文本节点 → 本接口，
    豆包同时看到所有图和指令，一次产出，不再需要 DeepSeek 中转。
    """
    acc = next(
        (a for a in pool.snapshot() if a.get("logged_in") and a.get("img_available")),
        None,
    )
    if not acc:
        raise HTTPException(400, "没有可用且已登录的豆包账号，请先扫码登录")
    prompt = prompt.strip()
    if not prompt:
        raise HTTPException(400, "指令不能为空")
    uploads = [u for u in images if u and getattr(u, "filename", None)]
    if not uploads:
        raise HTTPException(400, "至少需要一张图片")
    def _retryable(msg: str) -> bool:
        return any(k in msg for k in ("访问频繁", "710022002", "系统错误", "超时", "timeout", "502", "503", "504"))

    last_exc: Optional[Exception] = None

    # ── 第 1 步：上传只做一次（图片 uri 一直有效，重试时不需要也不应该重传）──
    attachments: List[Dict[str, str]] = []
    async with DoubaoChatClient.from_session(
        session_file=str(session_file(acc["id"])), timeout_seconds=300
    ) as client_up:
        for u in uploads[:MAX_IMAGE_ATTACHMENTS]:
            data = await u.read()
            fname = u.filename or "ref.png"
            # 大图先压缩：TOS 上传对大文件偶发 Empty Body，压缩后成功率高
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
                        log_hub.step(f"参考图压缩 {len(data)//1024}KB → {len(small)//1024}KB")
                        data, fname = small, "ref.jpg"
                except Exception:
                    pass
            meta = await client_up.upload_image(image_bytes=data, filename=fname)
            if meta.get("uri"):
                attachments.append(meta)
    log_hub.step(
        f"多图识图：已上传 {len(attachments)}/{len(uploads)} 张",
        account_id=acc["id"],
    )
    if not attachments:
        raise HTTPException(502, "所有参考图上传失败，请稍后重试")

    # ── 第 2 步：只重试对话（限流时空回复也算可重试）──
    for attempt in range(3):
        try:
            async with DoubaoChatClient.from_session(
                session_file=str(session_file(acc["id"])), timeout_seconds=300
            ) as client:
                result = await client.chat_completion(
                    prompt, image_attachments=attachments or None
                )
                if not (getattr(result, "text", "") or "").strip():
                    raise RuntimeError("豆包返回了空内容（可能仍在限流中）")
            break
        except Exception as exc:
            last_exc = exc
            msg = str(exc)
            if attempt < 2 and _retryable(msg):
                wait = 15 if attempt == 0 else 30
                log_hub.warn(
                    f"多图识图第 {attempt + 1} 次失败（{msg[:80]}），{wait}s 后重试",
                    account_id=acc["id"],
                )
                await asyncio.sleep(wait)
                continue
            log_hub.error(f"豆包多图识图失败: {msg}", account_id=acc["id"])
            raise HTTPException(500, f"豆包多图识图失败: {msg}")
    else:
        raise HTTPException(500, f"豆包多图识图失败: {last_exc}")
    log_hub.ok(f"豆包多图识图完成（{len(attachments)} 图）", account_id=acc["id"])
    return {"text": result.text}


@app.post("/api/vision")
async def api_vision(prompt: str = Form(...), image: UploadFile = File(...)):
    """豆包识图：上传一张图片，让豆包生成/反推提示词。"""
    acc = next(
        (a for a in pool.snapshot() if a.get("logged_in") and a.get("img_available")),
        None,
    )
    if not acc:
        raise HTTPException(400, "没有可用且已登录的豆包账号，请先扫码登录")
    data = await image.read()
    filename = image.filename or "image.png"
    try:
        async with DoubaoChatClient.from_session(
            session_file=str(session_file(acc["id"])), timeout_seconds=120
        ) as client:
            img = await client.upload_image(image_bytes=data, filename=filename)
            result = await client.chat_completion(text=prompt, image_attachments=[img])
    except Exception as exc:
        log_hub.error(f"豆包识图失败: {exc}", account_id=acc["id"])
        raise HTTPException(500, f"豆包识图失败: {exc}")
    log_hub.ok(f"豆包识图完成（账号 {acc['id']}）", account_id=acc["id"])
    return {"text": result.text}


async def _fetch_image_ori_raw_by_thread(thread_url: str, account_id: str) -> str:
    """通过豆包对话线程页解析无水印图片原图地址（复用 doubao-nomark 逻辑）。"""
    if not thread_url:
        return ""
    try:
        from doubao_parser.image import doubao_image_parse
        images = await doubao_image_parse(thread_url)
        if images:
            url = images[0].get("url", "")
            if url:
                return url.replace("&amp;", "&")
    except Exception as exc:
        log_hub.warn(f"获取 image_ori_raw 无水印地址失败，将使用原图地址: {exc}",
                     account_id=account_id)
    return ""


@app.post("/api/image")
async def api_image(
    prompt: str = Form(...),
    ratio: str = Form("1:1"),
    model: str = Form("doubao-seedream-5-0-lite"),
    quality: str = Form(""),
    clarity: str = Form(""),
    background: str = Form(""),
    count: int = Form(1),
    ref_image: Optional[UploadFile] = File(None),                  # 兼容旧版单图字段
    ref_images: Optional[List[UploadFile]] = File(default=None),   # 多张参考图
):
    """豆包 Seedream 生图：返回生成图片的 URL。

    ref_images / ref_image：参考图（图生图）。Seedream 4.0/4.5/5.0 支持多张，
    这里逐张上传后把 key 列表一起传给 generate_image 作为 attachments。

    `quality` / `clarity` / `background`：画布图片节点参数胶囊里的选项。
    ⚠️ 豆包生图客户端只吃 prompt/ratio/model，所以这三项**拼进提示词文本**
    （豆包按文本读参数）。以前它们被直接丢掉，用户看到的是「选了不生效」。
    """
    prompt = prompt.strip()
    if not prompt:
        raise HTTPException(400, "提示词不能为空")
    cnt = max(1, min(4, int(count or 1)))
    hint = "，".join(x for x in (
        f"画质{quality}" if quality else "",
        f"清晰度{clarity}" if clarity else "",
        f"背景{background}" if background else "",
    ) if x)
    if hint:
        prompt = f"{prompt}，{hint}"
        log_hub.step(f"生图参数已并入提示词：{hint}"
                     + (f"｜数量 {cnt}（当前通道单次出 1 张）" if cnt > 1 else ""))
    # ── 账号调度：按可用账号顺序逐个尝试；限流/风控直接换下一个账号 ──
    # 旧逻辑是「取第一个账号 + 原账号重试 3 次 + 降级重试 2 次」，一次点击最多
    # 产生 5 次豆包请求，遇限流还继续重试只会越试越封。现在改为：
    #   限流/风控 → 上报账号池并换号；瞬时故障 → 原账号短重试一次。
    # ⚠️ 生图必须看**图片额度**（`img_available`），不能看 `available`（那是视频额度）。
    #    原来共用一套，生图会吃掉视频额度 → 明明豆包还能生图，这里却判「没有可用账号」。
    avail = [
        a for a in pool.snapshot() if a.get("logged_in") and a.get("img_available")
    ]
    if not avail:
        # ⚠️ 全员风控隔离 ≠ 没登录：这两种要给**不同**的提示
        #   （用户 2026-10-23：全部隔离时直接提示，别让用户以为是登录问题）
        _all_q, _recover_in = pool.all_quarantined()
        if _all_q:
            _mins = max(1, int(round(_recover_in / 60.0)))
            raise HTTPException(503, (
                f"所有豆包账号都处于风控隔离中（最早约 {_mins} 分钟后自动恢复），"
                f"已停止本次生成以免长时间空等。"
                f"建议：① 到「账号池」再登录一个豆包账号（可并行生成）；② 稍后重试。"
            ))
        raise HTTPException(400, "没有可用且已登录的豆包账号，请先扫码登录")

    uploads: List[UploadFile] = [
        u for u in (ref_images or []) if u and getattr(u, "filename", None)
    ]
    if ref_image is not None and getattr(ref_image, "filename", None):
        uploads.append(ref_image)

    def _is_rate_limited(msg: str) -> bool:
        """限流：应当换账号，而不是原账号重试（越重试越封）。

        ⚠️ 671010000「params invalid」也算**风控限流**（用户 2026-11-12 反复报这个错）：
           实测它是**间歇性**的 —— 完全相同的代码、同样的图、同样的账号，
           有时成功有时被拒（连续多次上传时必现）。
           说明豆包按**请求频率**做了风控，不是参数真的不对。
           ⚠️ 必须放这里（而不是 _is_transient）：
              _is_transient 走的是「**原账号** sleep 4 秒后再来一次」——
              风控窗口没过去，再来一次照样被拒，还把真正的错误盖住了。
              当成限流 → **换账号**才有意义。
        """
        return any(k in msg for k in ("访问频繁", "710022002", "频繁",
                                     "671010000", "params invalid"))

    def _is_captcha(msg: str) -> bool:
        """平台风控 / 验证码：该账号立即隔离。"""
        return any(k in msg for k in ("710022004", "验证码", "captcha", "Captcha"))

    def _is_quota_exhausted(msg: str) -> bool:
        """豆包明示「今日次数/额度已用尽」—— 这才是**豆包的真实额度**。

        ⚠️ 工作台不再自设每日上限（DAILY_*_QUOTA 已改为不拦截），
           能不能用完全听豆包的：豆包拒绝了才把账号当日置为不可用。
        ⚠️ 必须顶**图片**额度（kind="image"），不能顶视频额度 ——
           否则豆包拒绝一次生图，会把生视频能力一起废掉。"""
        return any(
            k in msg for k in (
                "今日生成次数已达上限", "次数已达上限", "今日次数已用完",
                "额度已用尽", "额度用尽", "已达每日上限", "每日上限",
                "超出免费额度", "免费额度已用完", "剩余次数", "次数不足",
            )
        )

    def _is_transient(msg: str) -> bool:
        """瞬时故障（服务端错误 / 超时）：值得原账号再试一次。"""
        return any(
            k in msg
            for k in ("系统错误", "710020702", "system error",
                      "超时", "timeout", "Timeout", "502", "503", "504")
        )

    # ⚠️⚠️ 上传结果**按账号缓存**（用户 2026-11-12 报「671010000 params invalid」时挖出来的）：
    #   原来的流程是「上传 → 生图 → 生图失败 → sleep 4s → **整个重来（又上传一遍）**」。
    #   而豆包对**连续上传**有频率风控 → 第二次上传必被拒（671010000），
    #   于是用户看到的报错是「params invalid」，**真正的错误被完全盖住**。
    #   ✅ 图片 uri 一直有效（1 小时），重试时**直接复用已上传的 key**，不再重传。
    _ref_cache: Dict[str, List[str]] = {}

    async def _attempt(acc_id: str):
        """用指定账号跑一次生图（含参考图上传），返回 (结果, 参考图 key 列表)。"""
        async with DoubaoChatClient.from_session(
            session_file=str(session_file(acc_id)), timeout_seconds=180
        ) as client:
            ref_keys: Optional[List[str]] = None
            cached = _ref_cache.get(acc_id)
            if cached:
                ref_keys = cached
                log_hub.step(f"复用已上传的参考图 key（{len(cached)} 张），不重复上传",
                             account_id=acc_id)
            elif uploads:
                got: List[str] = []
                for u in uploads[:MAX_IMAGE_ATTACHMENTS]:
                    data = await u.read()
                    # 统一转 PNG（webp/gif 等豆包不认的格式在这里就被换掉）
                    data, fname = _as_png(data, u.filename or "")
                    meta = await client.upload_image(
                        image_bytes=data, filename=fname
                    )
                    k = meta.get("uri") or None
                    if k:
                        got.append(k)
                ref_keys = got or None
                if got:
                    _ref_cache[acc_id] = got
                log_hub.step(
                    f"生图参考图已上传 {len(got)}/{len(uploads)} 张，可用 key={len(got)}",
                    account_id=acc_id,
                )
            # ⚠️ 参考图要用 **ref_image_keys**（复数）传列表。
            #   旧版 doubao2api 的 ref_image_key 自己兼容 list（本地补丁），
            #   新版 0.2.0 把它拆成 ref_image_key(单) / ref_image_keys(列表)，
            #   继续传 ref_image_key=列表 → 整个 list 被塞进 attachments → 豆包报错。
            res = await client.generate_image(
                prompt=prompt, ratio=ratio, model=model,
                **({"ref_image_keys": ref_keys} if ref_keys else {})
            )
            return res, ref_keys

    result = None
    ref_keys: Optional[List[str]] = None
    last_exc: Optional[Exception] = None
    used_acc = ""
    tried: List[str] = []

    for acc in avail:
        aid = acc["id"]
        delay = pool.recommended_delay(aid)      # 距该账号上次使用的节流等待
        if delay > 0:
            await asyncio.sleep(min(delay, 20))
        try:
            result, ref_keys = await _attempt(aid)
            used_acc = aid
            pool.report_success(aid, cost=1, kind="image")     # 旧代码从不调用 → 统计一直停在 9-05
            break
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            tried.append(aid)
            msg = str(exc)
            if _is_captcha(msg):
                pool.report_captcha(aid)
                log_hub.warn(f"账号 {aid} 触发风控，换下一个账号", account_id=aid)
                continue
            if _is_quota_exhausted(msg):
                # 豆包自己说「今天这个号不能生成了」→ 顶满**图片**额度并换号。
                pool.mark_quota_exhausted(aid, reason="豆包提示今日额度已用尽",
                                          kind="image")
                log_hub.warn(f"账号 {aid} 今日生图额度已用尽（豆包返回），换下一个账号",
                             account_id=aid)
                continue
            if _is_rate_limited(msg):
                # ⚠️⚠️ **限流必须用短期冷却，不能用 report_failure**
                #   （用户 2026-11-17 反复报「710022002 访问频繁，已试 2 个账号」时挖出来的）
                #   report_failure 会累计 consecutive_failures，达到阈值就把账号
                #   **隔离数小时** —— 于是「偶尔限流一下」被升级成「这个号几小时不能用」，
                #   用户越试越绝望。限流是**正常的频率保护**，不该算账号故障。
                #   ✅ report_soft_cooldown：只压一小段冷却，不累计失败次数。
                pool.report_soft_cooldown(aid, minutes=10, reason="限流")
                log_hub.warn(f"账号 {aid} 被限流，冷却 10 分钟后可用；换下一个账号",
                             account_id=aid)
                continue
            if _is_transient(msg):
                pool.report_failure(aid, reason="瞬时错误")
                log_hub.warn(f"账号 {aid} 瞬时错误，原账号重试一次", account_id=aid)
                await asyncio.sleep(4)
                try:
                    result, ref_keys = await _attempt(aid)
                    used_acc = aid
                    pool.report_success(aid, cost=1, kind="image")
                    break
                except Exception as exc2:  # noqa: BLE001
                    last_exc = exc2
                    continue
            # 内容审核等不可重试错误：直接抛给前端，不再浪费请求
            log_hub.error(f"豆包生图失败（不可重试）: {exc}", account_id=aid)
            raise HTTPException(500, f"豆包生图失败: {exc}")

    if result is None:
        detail = str(last_exc) if last_exc is not None else "无可用账号"
        log_hub.error(f"所有账号均失败（已试 {tried}）: {detail[:200]}")

        # ⚠️⚠️ **先判「登录过期」再判限流**（用户 2026-11-17：
        #   「已经过去很久没有使用了为何在限流」——问题问得对，根本不是限流）。
        #   实测：两个账号 refresh-nicknames 都回 `session_expired`，
        #   而豆包对**过期会话**返回的正是 710022002「当前服务访问频繁」——
        #   它把「请重新登录」包装成「限流」，误导性极强。
        #   旁证：同一账号 `upload_image` 能成功（走 TOS，鉴权宽松），
        #        只有 `generate_image`（需要完整会话）被拒 → 典型的会话失效。
        #   ✅ 看到 session_expired 就直说，别再让用户干等或白折腾账号池。
        _expired = []
        for _aid in (tried or []):
            _a = pool.get(_aid)
            if _a and str(getattr(_a, "nickname", "") or "") == "session_expired":
                _expired.append(_aid)
        if _expired and len(_expired) == len(tried or []):
            raise HTTPException(
                401,
                f"豆包登录已过期（{len(_expired)} 个账号都失效了），不是限流。\n"
                f"· 到「设置 → 豆包账号」点「扫码登录」，重新扫一次即可；\n"
                f"· 建议同时登录 2 个以上账号轮换，单账号容易被限流。\n"
                f"（豆包对过期会话返回的是「访问频繁」，属于它的混淆话术）"
            )
        # ⚠️ 全账号都是**限流**时，技术错误码对用户毫无意义（用户 2026-11-17 一直看到
        #   「710022002 params invalid / 访问频繁」只会以为程序坏了）。
        #   ✅ 翻译成一句能行动的话：等多久、怎么根治。
        if _is_rate_limited(detail):
            raise HTTPException(
                429,
                f"豆包那边正在限流（当前 {len(tried)} 个账号都被挡），不是程序故障。\n"
                f"· 等 3~5 分钟再点一次生成即可；\n"
                f"· 想立即可用：到「设置 → 豆包账号」再扫码登录 1~2 个账号，"
                f"多账号轮换能明显减少撞限流。\n"
                f"（原始返回：{detail[:120]}）"
            )
        raise HTTPException(
            500, f"豆包生图失败（已试 {len(tried)} 个账号）: {detail[:200]}"
        )

    # 9-20 版上游移除了 ImageGenerationResult.conversation_id，
    # 没有 thread 链接就拿不到 image_ori_raw（无水印原图）。
    # 新版 GeneratedImage 只提供 key/thumb_url/ori_url/raw_url，
    # 且上游注释说明水印由 CDN 模板强制、无法绕过。
    thread_url = ""
    conv = getattr(result, "conversation_id", "")
    if conv:
        thread_url = f"https://www.doubao.com/thread/{conv}"
    no_mark_url = (
        await _fetch_image_ori_raw_by_thread(thread_url, used_acc)
        if thread_url else ""
    )

    if not result.images:
        raise HTTPException(502, "豆包未返回图片")
    img = result.images[0]
    log_hub.ok(f"豆包生图完成（账号 {used_acc}）", account_id=used_acc)
    picked = (
        no_mark_url
        or getattr(img, "ori_raw_url", "")
        or img.ori_url
        or img.raw_url
        or img.thumb_url
    )
    return {
        "image_url": picked,
        "width": img.width,
        "height": img.height,
        "key": img.key,
        "used_ref": bool(ref_keys),
        "ref_count": len(ref_keys or []),
    }


@app.get("/api/tasks")
async def api_tasks():
    return {"tasks": runner.public_tasks()}


@app.get("/api/task/{task_id}")
async def api_task(task_id: str):
    """按 id 精确查一个任务。

    ⚠️ 为什么需要（用户 2026-10-18）：`/api/tasks` 默认只返回**最近 30 条**，
    画布上任务一多，正在等确认的那个就可能被挤出列表 →
    前端读不到 message → 「打开豆包网页端」按钮不出现。
    ✅ 这里提供按 id 精确查。
    """
    t = runner.tasks.get(task_id)
    print(f"[DBG] task_id={task_id} 内存命中={t is not None}", flush=True)
    if t is None:
        print(f"[DBG] 查本地: conv={_saved_conversation_id(task_id)!r} acct={_saved_account_id(task_id)!r}", flush=True)
        # ⚠️⚠️ hub 重启后**内存任务表会清空**，但本地 DB 里存着
        #   `result.conversation_id`（本轮刚加的持久化）。
        #   失败提示里的「打开豆包网页确认」正是重启后最需要的入口 ——
        #   不能因为内存丢了就说「任务不存在」让用户无路可走。
        # ✅ 退而查本地任务：只要会话 id 还在，就能照样用该账号 cookies 打开网页。
        conv_saved = _saved_conversation_id(task_id)
        acct = _saved_account_id(task_id)
        if conv_saved and acct:
            from .config import account_dir
            from .browser_confirm import open_manual_confirm_in_browser
            import threading
            cookies = _load_cookies(acct)
            # ⚠️ 用**线程**起浏览器：这里是 async 路由，Playwright 同步 API
            #   跑在事件循环里会阻塞整个 hub（其它任务全部卡住）。
            threading.Thread(
                target=open_manual_confirm_in_browser,
                args=(cookies, conv_saved, account_dir(acct) / "browser", 900),
                daemon=True,
            ).start()
            return {"ok": True, "mode": "recovered", "conversation_id": conv_saved,
                    "account_id": acct}
        return {"ok": False,
                "error": "豆包会话已随服务重启失效（本地也没留下会话 id），请重新提交"}
    return {"ok": True, "task": t.public()}


def _saved_conversation_id(provider_task_id: str) -> str:
    """从本地 DB 取该 provider 任务持久化的豆包会话 id（hub 重启后用）。"""
    try:
        # ⚠️ hub 的包根是 backend/（sys.path 里有），所以这里 import 路径**不带点**：
        #    会 ImportError（实测）。用绝对导入。
        import json as _json
        from backend import db as _db
        # ⚠️⚠️ **必须先 init()**：hub 是独立挂载的 app、启动流程里没跑过
        #   `db.init()` → query() 直接 AssertionError（实测）。
        #   这就是「重启后按会话 id 找回」一直返回「任务不存在」的真因。
        try:
            _db.init()
        except Exception:
            pass
        rows = _db.query(
            "SELECT result FROM tasks WHERE provider_task_id=? ORDER BY updated_at DESC",
            (provider_task_id,),
        )
        for r in rows:
            try:
                res = _json.loads(r["result"] or "{}")
            except (TypeError, ValueError):
                continue
            cid = str(res.get("conversation_id") or "")
            if cid:
                return cid
    except Exception:
        pass
    return ""


def _saved_account_id(provider_task_id: str) -> str:
    """从本地 DB 取该任务用的账号 id。"""
    try:
        import json as _json
        from backend import db as _db
        try:
            _db.init()
        except Exception:
            pass
        rows = _db.query(
            "SELECT result FROM tasks WHERE provider_task_id=? ORDER BY updated_at DESC",
            (provider_task_id,),
        )
        for r in rows:
            try:
                res = _json.loads(r["result"] or "{}")
            except (TypeError, ValueError):
                continue
            aid = str(res.get("account_id") or "")
            if aid:
                return aid
    except Exception:
        pass
    return ""


def _load_cookies(account_id: str) -> dict:
    """读该账号自己的 session cookies（弹出来的窗口才是已登录的）。"""
    try:
        from .config import session_file
        sf = session_file(account_id)
        if sf.exists():
            import json as _json
            return dict(_json.loads(sf.read_text(encoding="utf-8")).get("cookies") or {})
    except Exception:
        pass
    return {}


# 取消时给豆包会话发的一句话（用户 2026-10-21 明确要求）。
_CANCEL_NOTE = "取消这次生成，不要继续"


async def _send_cancel_note(task) -> None:
    """取消后往那个豆包会话补一句「取消这次生成，不要继续」。

    ⚠️ 这只是**告知**，不是撤销：
       · 豆包侧已经开始的那次生成照常跑、额度照扣（接口没有可靠的取消能力）；
       · 没开始生成（还停在等你确认）时，这句能阻止它继续往下走。
    ⚠️ 用**生成该任务的那个账号**的登录态，且必须发到**当前会话**
       （确认之后豆包会换会话，task.conversation_id 已经被 on_conversation_id 更新到最新）。
    ⚠️ 独立跑、失败只记日志 —— 绝不能让「发消息失败」把取消本身搞成失败。
    """
    # 先等 2 秒：让轮询协程先被取消、退出，避免两个客户端同时用同一份登录态
    await asyncio.sleep(2)
    conv = (getattr(task, "conversation_id", "") or "").strip()
    acc = (getattr(task, "account_id", "") or "").strip()
    if not conv or not acc:
        log_hub.log("取消：该任务还没有豆包会话，未发送任何消息", level="info",
                    task_id=task.id, account_id=acc)
        return
    try:
        from .config import session_file
        from .video_v2 import _pull_chain, send_text_v2

        client = DoubaoChatClient.from_session(
            session_file=str(session_file(acc)), timeout_seconds=90,
        )
        async with client:
            data = await _pull_chain(client, conv)
            await send_text_v2(
                client, conv, _CANCEL_NOTE, data,
                trace_log=lambda lv, msg: log_hub.log(
                    msg, level=lv, task_id=task.id, account_id=acc),
            )
        log_hub.ok(f"已通知豆包：{_CANCEL_NOTE}", task_id=task.id, account_id=acc)
    except Exception as exc:  # noqa: BLE001
        log_hub.warn(
            f"通知豆包取消失败（不影响已取消的状态）：{str(exc)[:160]}",
            task_id=task.id, account_id=acc,
        )


@app.post("/api/tasks/{task_id}/cancel")
async def api_cancel_task(task_id: str):
    """取消生成（用户在「视频日志」里点「取消生成」）。

    ⚠️ 豆包那边已经开始的那次生成不会退额度，这个接口的作用是：
      立刻停止我们这边的轮询/等待，避免继续白占账号与队列；
      另外补发一句「取消这次生成，不要继续」告知豆包（用户 2026-10-21 要求）。
    """
    task = runner.get(task_id)
    ok = runner.cancel(task_id)
    if ok and task is not None:
        # 后台发，不阻塞取消响应；结果写进实时日志
        asyncio.create_task(_send_cancel_note(task))
    return {"ok": ok, "status": "cancelled" if ok else "not_found"}


@app.post("/api/tasks/{task_id}/confirm_params")
async def api_confirm_params(task_id: str, request: Request = None):
    """「核对参数并提交」：把豆包发来的**参数确认清单** + 确认语发回豆包。

    用户 2026-10-21：豆包在开始生成前会发一段「视频生成参数确认」文字，
    要把它导入「视频日志」，并在日志下方放一个按钮 —— 点它就等于
    "模拟真实用户在那段参数下面回了一句确认"，从而正式开始生成。

    ⚠️ 与 `open_confirm` 的区别：
       · open_confirm → 只是**打开网页**，让用户自己打字（不代填）
       · confirm_params → **代发一条消息**（用户主动点按钮才发，不是后台自动）
         历史踩坑：后台自动发消息会被豆包判人机验证 → 所以只做**用户点按钮**这条路。

    ⚠️ `send_text_v2` 需要 chain_data（会话链的当前状态）→ 先 `_pull_chain` 拉一次。
    """
    t = runner.tasks.get(task_id)
    if t is None:
        return {"ok": False, "error": "任务不存在（可能已随服务重启失效）"}
    text = (t.confirm_text or "").strip()
    if not text:
        return {"ok": False, "error": "没有待确认的参数清单（豆包这次没发参数确认）"}
    conv = (t.conversation_id or "").strip()
    if not conv:
        return {"ok": False, "error": "豆包会话尚未建立，请稍后再试"}

    from doubao2api.client import DoubaoChatClient  # noqa: E402

    from .config import session_file
    from .video_v2 import _CONFIRM_REPLY, _pull_chain, send_text_v2  # noqa: E402

    # ⚠️ 发消息要用**生成这个视频的那个账号**的登录态
    #   （accounts/<id>/.doubao_session.json），不能用别的账号。
    # ⚠️ 正文只发短确认，**不回显参数清单**：清单里含「请先确认参数」，
    #   回显后会被识别成"确认卡"本身 → 检测不到"用户已回复" → 又卡在等你确认。
    # ⚠️⚠️ 2026-10-21：用户要能在日志面板的输入框里**自己补一句备注**再发
    #   （比如「时长改成 10 秒」），所以这里接受可选 body {"text": "..."}。
    #   仍然强制：不得包含参数清单里的原句，否则又会卡回「等你确认」。
    payload = _CONFIRM_REPLY
    try:
        if request is not None:
            _body = await request.json()
            _t = str((_body or {}).get("text") or "").strip()
            if _t:
                if any(k in _t for k in ("视频生成参数确认", "请先确认", "确认以下参数")):
                    return {
                        "ok": False,
                        "error": "备注里不要带参数清单原文（豆包会把它当成「再次要求确认」，导致一直卡在等你确认）",
                    }
                payload = _t[:500]
    except Exception:  # noqa: BLE001
        pass

    async def _do() -> dict:
        try:
            sf = session_file(t.account_id)
            client = DoubaoChatClient.from_session(
                session_file=str(sf), timeout_seconds=120,
            )
            async with client:
                data = await _pull_chain(client, conv)
                await send_text_v2(
                    client, conv, payload, data,
                    trace_log=lambda lv, msg: log_hub.log(
                        msg, level=lv, task_id=t.id, account_id=t.account_id),
                )
            # ⚠️ 用户 2026-11-12：「前端页面点击确认生成后视频日志处也要显示确认生成，需要关联上」。
            # 前端（视频节点 / 日志面板）点了「确定生成」都会打这个接口，但两边各自弹一句
            # 「已发送确认…」→ 同一件事显示两遍。改成**后端统一写一条视频日志**，
            # 前端两边都从日志流里看（天然关联、也只显示一次）。
            try:
                from backend import log_bus as _log_bus
                _log_bus.publish('视频日志', 'info',
                                 '已发送确认，豆包开始生成', task_id=task_id)
            except Exception:  # noqa: BLE001
                pass
            return {"ok": True, "sent": payload[:200]}
        except Exception as exc:  # noqa: BLE001
            log_hub.error(
                f"发送参数确认失败：{str(exc)[:200]}",
                task_id=t.id, account_id=t.account_id,
            )
            return {"ok": False, "error": str(exc)[:300]}

    result = await _do()
    if result.get("ok"):
        # 发出确认 → 豆包会开始生成 → 解掉「等你确认」的钉住提示
        try:
            t.confirmed = True
            t._pinned_msg = False
        except Exception:
            pass
        log_hub.ok(
            "已提交参数确认，开始生成视频",
            task_id=t.id, account_id=t.account_id,
        )
    return result


@app.post("/api/tasks/{task_id}/open_confirm")
async def api_open_confirm(task_id: str):
    """打开豆包会话网页，让用户回复「确认 / 开始生成」。

    ⚠️ 为什么要有这个接口（用户 2026-10-18）：
      原来**自动**弹窗只试一次（`open_manual_confirm_in_browser`，headless=False）。
      实测那次 chrome 进程起来了但**窗口没出现** —— 用户根本没看到，
      任务就一直停在「等你确认」直到超时。
      ✅ 改成：把这一步变成**用户主动触发**，失败/错过还能再点。
      ⚠️ 只打开网页、**不代填内容** —— 自动回复「确认」会被豆包判为人机验证
        （历史踩坑：账号直接被风控）。
    """
    import asyncio

    t = runner.tasks.get(task_id)
    if t is None:
        # ⚠️⚠️ hub 重启后**内存任务表会清空**，但本地 DB 存着
        #   `result.conversation_id` 与 `account_id`（已持久化）。
        #   「打开豆包网页确认」正是重启后最需要的入口 ——
        #   不能一句「任务不存在」把用户挡在门外。
        # ✅ 退而查本地：只要会话 id 还在，就用该账号 cookies 照样打开网页。
        #   （这里之前犯过一次错：把找回逻辑插到了 `if t is None` 的 **return 之后**，
        #     永远执行不到 → 现象是"改了没反应、还是报任务不存在"。）
        conv_saved = _saved_conversation_id(task_id)
        acct_saved = _saved_account_id(task_id)
        if conv_saved and acct_saved:
            import threading
            from .config import account_dir
            from .browser_confirm import open_manual_confirm_in_browser
            cookies = _load_cookies(acct_saved)
            # ⚠️ 必须**放线程**里跑：这里是 async 路由，
            #   Playwright 的同步 API 直接跑会把整个事件循环卡住（其它任务全停）。
            threading.Thread(
                target=open_manual_confirm_in_browser,
                args=(cookies, conv_saved, account_dir(acct_saved) / "browser", 900),
                daemon=True,
            ).start()
            return {"ok": True, "mode": "recovered",
                    "conversation_id": conv_saved, "account_id": acct_saved}
        return {"ok": False,
                "error": "豆包会话已随服务重启失效（本地也没留下会话 id），请重新提交"}
    # ⚠️⚠️ **会话 id 可能还没到位**（用户 2026-10-18 实测点按钮就撞这个）：
    #   按钮现在「生成一开始就显示」，而豆包往往要几秒才回 SSE_ACK 给出
    #   conversation_id —— 那几秒点按钮必然失败，还弹一句「还没拿到…请稍候重试」，
    #   看着像坏了。
    # ✅ 这里**轮询等一小会儿**（最多 ~12 秒）再判定；豆包通常 3~5 秒就给。
    conv = ""
    for _ in range(12):
        conv = (t.conversation_id or "").strip()
        if conv:
            break
        await asyncio.sleep(1.0)
    if not conv:
        return {"ok": False, "error": "豆包会话尚未建立，请稍后再点（生成仍在继续）"}

    from .browser_confirm import open_manual_confirm_in_browser
    from .config import account_dir, session_file

    # ⚠️⚠️ cookies 必须从**该账号自己的 session 文件**读
    #   （`accounts/<account_id>/.doubao_session.json`）。
    #   之前用的是 `runner._client_cache.get(account_id).cookies` ——
    #   但 `_get_client()` 每次都**新建** client（不缓存），那个字典永远是空的！
    #   → 弹出来的是**未登录**的豆包页，用户看到登录框、根本不是那个账号。
    #   ✅ 现在直接读 session 文件，拿到的一定是**生成这个视频的那个账号**的登录态。
    cookies: dict = {}
    try:
        sf = session_file(t.account_id)
        if sf.exists():
            data = json.loads(sf.read_text(encoding="utf-8"))
            cookies = dict(data.get("cookies") or {})
    except Exception:
        cookies = {}

    # 后台线程里跑有头浏览器：它会占住主线程 180 秒，不能直接 await
    def _open():
        try:
            open_manual_confirm_in_browser(
                cookies, conv, account_dir(t.account_id) / "browser", 180,
            )
        except Exception:
            pass

    asyncio.create_task(asyncio.to_thread(_open))
    return {"ok": True, "conversation_id": conv,
            "message": "已打开豆包网页，请在页面里回复「确认」或「开始生成」"}


# ---------------------------------------------------------------------------
# 实时日志（SSE）
# ---------------------------------------------------------------------------

@app.get("/api/events")
async def api_events():
    async def stream():
        # 先补发历史，再持续推送
        for entry in log_hub.history():
            yield sse_format(entry)
        async for entry in log_hub.subscribe():
            yield sse_format(entry)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------------------
# 产物
# ---------------------------------------------------------------------------

@app.get("/api/videos")
async def api_videos():
    items = []
    for f in sorted(OUTPUT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
        items.append({
            "name": f.name,
            "size_mb": round(f.stat().st_size / 1048576, 1),
            "url": f"/output/{f.name}",
        })
    return {"videos": items}


app.mount("/output", StaticFiles(directory=str(OUTPUT_DIR)), name="output")
app.mount("/app/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def main() -> None:
    import uvicorn

    uvicorn.run(app, host=WEB_HOST, port=WEB_PORT, log_level="warning")


if __name__ == "__main__":
    main()
