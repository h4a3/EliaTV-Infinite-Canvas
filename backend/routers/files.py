# -*- coding: utf-8 -*-
"""文件上传与读取。

上传策略（与需求一致）：图片上传开放给画布；音频仅允许挂到音频节点；
视频文件由生成链路落盘，不走人工上传。
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..db import FILES_DIR, execute, new_id, now, query, query_one, resolve_file_path

router = APIRouter(prefix="/api/files", tags=["files"])

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".flac"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".avi"}
MIME = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
    ".ogg": "audio/ogg", ".flac": "audio/flac", ".mp4": "video/mp4",
    ".webm": "video/webm", ".mov": "video/quicktime", ".avi": "video/x-msvideo",
}


@router.post("")
async def upload(file: UploadFile = File(...), kind: str = "image"):
    suffix = Path(file.filename or "").suffix.lower()
    if kind == "image" and suffix not in IMAGE_EXTS:
        raise HTTPException(400, "画布上传仅支持图片（png/jpg/webp/gif）")
    if kind == "audio" and suffix not in AUDIO_EXTS:
        raise HTTPException(400, "音频节点支持 mp3/wav/m4a/ogg/flac")
    if kind == "video" and suffix not in VIDEO_EXTS:
        raise HTTPException(400, "视频节点支持 mp4/webm/mov/avi")
    if kind not in ("image", "audio", "video"):
        raise HTTPException(400, "不支持的文件类型")
    fid = new_id()
    dest = FILES_DIR / f"{fid}{suffix}"
    data = await file.read()
    if not data:
        raise HTTPException(400, "空文件")
    dest.write_bytes(data)
    execute("INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
            (fid, file.filename or fid, MIME.get(suffix, "application/octet-stream"),
             kind, len(data), str(dest), now()))
    return query_one("SELECT * FROM files WHERE id=?", (fid,))


@router.get("")
async def list_files(kind: str | None = None, include_deleted: int = 0):
    """素材库列表。

    默认排除「已被删除的图片节点引用」的文件（files.deleted_at 非空）——
    在画布上删掉图片节点时，对应文件会一起从素材库消失，和画布保持一致；
    撤销该删除时文件会自动恢复。需要看全部时传 include_deleted=1。
    """
    conds, args = [], []
    if kind:
        conds.append("kind=?")
        args.append(kind)
    if not include_deleted:
        conds.append("(deleted_at IS NULL OR deleted_at = '')")
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    return {"files": query(f"SELECT * FROM files {where} ORDER BY created_at DESC", tuple(args))}


@router.post("/{file_id}/restore")
async def restore_file(file_id: str):
    """把因删除节点而被隐藏的文件重新显示到素材库（撤销删除时调用）。"""
    execute("UPDATE files SET deleted_at=NULL WHERE id=?", (file_id,))
    return {"ok": True, "restored": file_id}

@router.get("/{file_id}/detail")
async def file_detail(file_id: str):
    """素材详情（LibTV 那个大图详情面板用）。

    返回：
      · file    —— 文件本身（含 rating）
      · creator —— 「豆包」还是「我」：能在 tasks 里按 file_id 找到生成任务 = 豆包生成；
                   找不到 = 人工上传 = 我
      · gen     —— 生成信息（提示词 / 模型 / 比例 / 清晰度 / 时长），来自那条生成任务
    """
    row = query_one("SELECT * FROM files WHERE id=?", (file_id,))
    if not row:
        raise HTTPException(404, "文件不存在")
    task = query_one(
        "SELECT * FROM tasks WHERE file_id=? AND status='done' ORDER BY updated_at DESC LIMIT 1",
        (file_id,))
    gen = {}
    creator = "我"
    if task:
        creator = "豆包"
        try:
            params = json.loads(task.get("params") or "{}")
        except Exception:
            params = {}
        result = {}
        try:
            result = json.loads(task.get("result") or "{}")
        except Exception:
            result = {}
        gen = {
            "prompt": params.get("prompt") or "",
            "model": params.get("model") or "",
            "ratio": params.get("ratio") or "",
            "clarity": params.get("clarity") or "",
            "duration": params.get("duration") or 0,
            "task_id": task.get("id") or "",
            "created_at": task.get("created_at") or task.get("updated_at") or "",
        }
    return {"file": row, "creator": creator, "gen": gen}


@router.patch("/{file_id}")
async def update_file(file_id: str, body: dict):
    """改素材的星级（0 = 清除评分，1~5 = 几星）。"""
    row = query_one("SELECT id FROM files WHERE id=?", (file_id,))
    if not row:
        raise HTTPException(404, "文件不存在")
    try:
        rating = int(body.get("rating", 0))
    except Exception:
        raise HTTPException(400, "rating 必须是数字")
    rating = max(0, min(5, rating))
    execute("UPDATE files SET rating=? WHERE id=?", (rating, file_id))
    return {"ok": True, "rating": rating}


@router.get("/{file_id}/raw")
async def raw(file_id: str):
    """读取原始文件（图片/视频/音频节点都从这里取），之前被我误删。"""
    row = query_one("SELECT * FROM files WHERE id=?", (file_id,))
    if not row:
        raise HTTPException(404, "文件不存在")
    return FileResponse(resolve_file_path(row["path"]), media_type=row["mime"], filename=row["name"])


@router.delete("/{file_id}")
async def delete_file(file_id: str):
    row = query_one("SELECT * FROM files WHERE id=?", (file_id,))
    if not row:
        raise HTTPException(404, "文件不存在")
    resolve_file_path(row["path"]).unlink(missing_ok=True)
    execute("DELETE FROM files WHERE id=?", (file_id,))
    return {"ok": True}
