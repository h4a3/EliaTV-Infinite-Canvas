# -*- coding: utf-8 -*-
"""外接模型管理接口。

模型分两类：豆包（内置，走 hub）与外接（用户自接 API，走 OpenAI 兼容协议）。
本模块只管外接模型的增删改查；实际调用逻辑在 backend/custom_models.py。
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import query_one

from .. import custom_models
from ..providers import presets

router = APIRouter(prefix="/api/custom-models", tags=["custom-models"])


@router.get("/protocol-plugins")
async def list_protocol_plugins():
    """协议插件清单（声明式 manifest）。设置页用来展示「有哪些供应商只需写 JSON」。"""
    from .. import protocol_plugins as pp
    try:
        return {"plugins": pp.list_plugins()}
    except pp.PluginError as exc:
        return {"plugins": [], "error": str(exc)}


class AudioIn(BaseModel):
    model: str                       # custom:<id> 或 custom:<id>:<pluginId>
    text: str
    voice: str = ""
    response_format: str = "mp3"      # mp3|wav|opus|aac|flac|pcm
    speed: float | None = None
    canvas_id: str = ""
    source_node_id: str = ""
    client_op_id: str = ""


@router.post("/generate-audio")
async def generate_audio(body: AudioIn):
    """语音合成：外接模型专用。返回 file_id，前端回填到音频节点。"""
    from .. import custom_models as cm
    from ..db import FILES_DIR, execute, new_id, now

    text = (body.text or "").strip()
    if not text:
        raise HTTPException(400, "要朗读的文本不能为空")

    # ⚠️⚠️ 幂等：**必须在 `await` 之前先占位**（用户 2026-10-23）。
    #   原来只在开头查一次、生成完才写 task 行 —— 两步之间隔着
    #   `await cm.generate_audio(...)`，**并发的两次点击都会通过检查**
    #   → 调两次付费 TTS。
    #   ✅ 现在：查到「已成功」→ 直接返回；「还在生成」→ 409 拦住；
    #      「上次失败」→ 清掉旧记录重来；没有记录 → **先插一条 running 占位**。
    # ⚠️ 先做**无副作用**的校验（模型是否存在），再插占位行。
    #   否则模型填错时占位行会永远停在 running → 之后每次都 409，用户被锁死。
    # model 形如 custom:<id>[:<pluginId>]
    raw = body.model[len("custom:"):] if body.model.startswith("custom:") else body.model
    mid, _, plugin_id = raw.partition(":")
    cfg = next((m for m in cm.list_models() if m.get("id") == mid), None)
    if not cfg:
        raise HTTPException(404, "外接模型不存在，请到「设置 → 模型与账号」检查")

    # 请求体指纹：同 id 但换了文本/音色 → 409，而不是静默返回上一段音频
    from .generate import operation_fingerprint
    fingerprint = operation_fingerprint({
        "kind": "audio", "model": body.model, "text": text, "voice": body.voice,
        "response_format": body.response_format, "speed": body.speed,
        "canvas_id": body.canvas_id, "source_node_id": body.source_node_id,
    })

    task_id = ""
    if body.client_op_id:
        prev = query_one(
            "SELECT id, status, result, client_op_hash FROM tasks WHERE client_op_id=?",
            (body.client_op_id,))
        if prev:
            stored = prev["client_op_hash"] or ""
            if stored and stored != fingerprint:
                raise HTTPException(409, {
                    "error": "同一个提交 id 但朗读内容/音色不同，请刷新页面后重新提交",
                    "code": "operation_conflict",
                })
            try:
                prev_data = json.loads(prev["result"] or "{}")
            except Exception:  # noqa: BLE001
                prev_data = {}
            if prev_data.get("file_id"):
                return {"ok": True, "file_id": prev_data["file_id"], "deduped": True}
            if prev["status"] == "running":
                raise HTTPException(
                    409, "这条语音正在生成中，请稍候（同样的请求不会重复计费）")
            # 上次失败了 → 允许重试，把旧记录清掉
            execute("DELETE FROM tasks WHERE id=?", (prev["id"],))
        if body.canvas_id:
            task_id = f"aud_{new_id()}"
            execute(
                "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,"
                "params,result,created_at,updated_at,client_op_id,client_op_hash) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (task_id, body.canvas_id, body.source_node_id, "audio", "running",
                 json.dumps({"text": text[:500], "model": body.model}, ensure_ascii=False),
                 json.dumps({"progress": "正在合成语音…"}, ensure_ascii=False),
                 now(), now(), body.client_op_id, fingerprint))

    def _mark_failed() -> None:
        """生成失败 → 把占位行标成 failed，让用户能原样重试（不会被 409 卡住）。"""
        if not task_id:
            return
        try:
            execute("UPDATE tasks SET status='failed', updated_at=? WHERE id=?",
                    (now(), task_id))
        except Exception:  # noqa: BLE001
            pass

    try:
        audio, mime = await cm.generate_audio(
            cfg, text, body.voice, body.response_format, body.speed,
            plugin_id=plugin_id or (cfg.get("protocol_plugin") or ""))
    except HTTPException:
        _mark_failed()
        raise
    except Exception as exc:  # noqa: BLE001
        _mark_failed()
        raise HTTPException(502, f"音频生成失败（{cfg.get('name') or cfg.get('model')}）："
                                 f"{type(exc).__name__}: {str(exc)[:300]}") from exc

    ext = {"mpeg": "mp3", "mp3": "mp3", "wav": "wav", "opus": "opus",
           "aac": "aac", "flac": "flac", "pcm": "pcm"}.get(
        (body.response_format or "mp3").lower(), "mp3")
    fid = new_id()
    fpath = FILES_DIR / f"{fid}.{ext}"
    fpath.write_bytes(audio)
    execute("INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
            (fid, f"{fid}.{ext}", mime, "audio", len(audio), str(fpath), now()))

    # 把占位行更新成「已完成」——**不再 INSERT 新行**（占位已在 await 之前插好）。
    if task_id:
        try:
            execute("UPDATE tasks SET status='done', result=?, updated_at=? WHERE id=?",
                    (json.dumps({"progress": "音频已生成", "file_id": fid},
                                ensure_ascii=False), now(), task_id))
        except Exception:  # noqa: BLE001
            pass
    elif body.client_op_id and body.canvas_id:
        # 没插占位（缺 canvas_id 等）→ 补一条记录，至少让后续重试能去重
        try:
            execute(
                "INSERT OR IGNORE INTO tasks(id,canvas_id,source_node_id,provider,status,"
                "params,result,created_at,updated_at,client_op_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (f"aud_{fid[:10]}", body.canvas_id, body.source_node_id, "audio", "done",
                 json.dumps({"text": text[:500], "model": body.model}, ensure_ascii=False),
                 json.dumps({"progress": "音频已生成", "file_id": fid}, ensure_ascii=False),
                 now(), now(), body.client_op_id))
        except Exception:  # noqa: BLE001
            pass

    return {"ok": True, "file_id": fid, "name": f"{fid}.{ext}",
            "size": len(audio), "mime": mime}


@router.post("/protocol-plugins/reload")
async def reload_protocol_plugins():
    """重载插件目录（新增/改了 manifest 之后调用，无需重启服务）。"""
    from .. import protocol_plugins as pp
    pp.reload()
    return {"ok": True, "plugins": pp.list_plugins()}


class ModelIn(BaseModel):
    name: str = ""
    kind: str = "image"          # image | video
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    note: str = ""


@router.get("/presets")
async def list_presets() -> Dict[str, Any]:
    """添加供应商时展示的预设目录（分组）。"""
    return {"groups": presets()}


@router.get("")

async def list_models() -> Dict[str, Any]:
    """列出所有外接模型（api_key 打码，不回传明文）。"""
    items: List[Dict[str, Any]] = []
    for m in custom_models.list_models():
        safe = dict(m)
        key = safe.get("api_key") or ""
        safe["api_key"] = (key[:6] + "…" + key[-4:]) if len(key) > 12 else ("已设置" if key else "")
        safe["api_key_set"] = bool(key)
        items.append(safe)
    return {"models": items}


@router.post("")
async def create_model(body: ModelIn) -> Dict[str, Any]:
    if not body.base_url.strip():
        raise HTTPException(400, "请填写 Base URL")
    if not body.model.strip():
        raise HTTPException(400, "请填写模型名")
    item = custom_models.add_model(body.model_dump())
    return {"ok": True, "model": item}


@router.put("/{mid}")
async def update_model(mid: str, body: ModelIn) -> Dict[str, Any]:
    # api_key 传空串表示「不改动」，避免前端只显示打码值把真 key 覆盖没了
    data = body.model_dump()
    if not data.get("api_key"):
        data.pop("api_key", None)
    hit = custom_models.update_model(mid, data)
    if not hit:
        raise HTTPException(404, "模型不存在")
    return {"ok": True, "model": hit}


@router.delete("/{mid}")
async def delete_model(mid: str) -> Dict[str, Any]:
    if not custom_models.remove_model(mid):
        raise HTTPException(404, "模型不存在")
    # 模型没了，它的测速记录也一起清（列表里会显示那个数字，留着会误导）
    from .. import model_usage_store
    model_usage_store.forget([mid, f"custom:{mid}"])
    return {"ok": True}


class TestIn(BaseModel):
    prompt: str = "一只橘猫坐在窗台上看夕阳"


class ChatIn(BaseModel):
    prompt: str
    images: List[Dict[str, str]] = []      # [{name, mime, b64}]，多模态识图用
    timeout: float = 180


@router.post("/{mid}/chat")
async def chat_model(mid: str, body: ChatIn) -> Dict[str, Any]:
    """文本节点的对话入口：只有 kind=='chat' 的外接模型可用。

    图片节点的生图、视频节点的生视频各自走独立端点，这里只管纯文本/多模态对话。
    """
    cfg = next((m for m in custom_models.list_models() if m.get("id") == mid), None)
    if not cfg:
        raise HTTPException(404, "模型不存在")
    if (cfg.get("kind") or "image") != "chat":
        raise HTTPException(400, f"该模型是「{cfg.get('kind')}」用途，不能用于文本对话")
    if not (body.prompt or "").strip() and not body.images:
        raise HTTPException(400, "提示词为空")
    try:
        text = await custom_models.chat_once(
            cfg, body.prompt, timeout=body.timeout,
            images=body.images or None, max_tokens=2048,
        )
        return {"ok": True, "text": text, "model": cfg.get("model")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "text": "", "error": f"{type(exc).__name__}: {str(exc)[:400]}"}


@router.post("/{mid}/test")
async def test_model(mid: str, body: Optional[TestIn] = None) -> Dict[str, Any]:
    """连通性测试：真发一次请求，把错误原文带回来，方便用户自查。"""
    cfg = None
    for m in custom_models.list_models():
        if m.get("id") == mid:
            cfg = m
            break
    if not cfg:
        raise HTTPException(404, "模型不存在")
    prompt = (body.prompt if body else "") or "一只橘猫坐在窗台上看夕阳"
    kind = cfg.get("kind") or "image"
    try:
        if kind == "image":
            data = await custom_models.generate_image(cfg, prompt, "1:1", timeout=120)
            return {"ok": True, "message": f"测试成功，返回图片 {len(data)} 字节"}
        if kind == "chat":
            # 对话模型走 /chat/completions；之前这里漏了判断，
            # chat 模型会掉进 video 分支，被打成 /videos/generations 的 404。
            text = await custom_models.chat_once(cfg, prompt, timeout=90, max_tokens=64)
            return {"ok": True, "message": f"测试成功，对话返回 {len(text)} 字",
                    "raw": text[:200]}
        if kind == "audio":
            # 语音合成：真发一次，返回字节数（不落盘，测完即弃）
            data, mime = await custom_models.generate_audio(
                cfg, prompt, timeout=90, response_format="mp3")
            return {"ok": True,
                    "message": f"测试成功，音频 {len(data)} 字节（{mime}）"}
        payload = await custom_models.generate_video(cfg, prompt, timeout=120)
        return {"ok": True, "message": "接口已响应", "raw": str(payload)[:300]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"{type(exc).__name__}: {str(exc)[:300]}"}


class ProbeIn(BaseModel):
    base_url: str
    api_key: str = ""
    use_env_proxy: bool = False
    import_all: bool = False        # true = 检测完直接全部导入
    only: List[str] = []            # 指定只导入这些模型名（为空则按 import_all）


@router.post("/detect")
async def detect_models(body: ProbeIn):
    """检测某家中转的可用模型；import_all=True 时直接批量导入。"""
    cfg = {"base_url": body.base_url, "api_key": body.api_key,
           "use_env_proxy": body.use_env_proxy}
    res = await custom_models.fetch_remote_models(cfg)
    if not res["ok"]:
        return {"ok": False, "error": res["error"], "models": []}

    if body.import_all:
        wanted = res["models"] if not body.only else [
            m for m in res["models"] if m["id"] in set(body.only)]
        done = custom_models.import_models(cfg, wanted)
        return {"ok": True, "found": len(res["models"]), "imported": done,
                "models": res["models"]}
    return {"ok": True, "found": len(res["models"]), "models": res["models"]}
