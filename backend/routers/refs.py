"""参考图鉴代理：RuiC-PoseAtlas（HRuiCcc/RuiC-PoseAtlas，1.5k star）。

用户 2026-11-12：「从 GitHub 寻找 RuiC-PoseAtlas 这个项目加入到风格库成一个板块」
+「我记得还能添加衣服的」+「能一键插入画布」。

上游内容：
  · 姿态 288 组 × 5 视角（front/high/side/low/diag）≈ 1440 张线稿
  · 衣装 1407 套 × 8 分类（春夏秋冬…），无人物试衣图

⚠️ 为什么全部走后端代理（和风格库同一个理由）：
   仓库在 GitHub 上（约 800MB），国内直连 raw.githubusercontent 基本不可用，
   jsDelivr 单次也要 2 秒左右。后端拉一次落盘，之后全走本地磁盘。
"""
from __future__ import annotations

import asyncio
import json
import urllib.request
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import FileResponse, Response

from ..db import FILES_DIR, execute, new_id, now, query_one

router = APIRouter(prefix="/api/refs", tags=["refs"])

GH = "https://cdn.jsdelivr.net/gh/HRuiCcc/RuiC-PoseAtlas@main/"
_ROOT = Path(__file__).resolve().parents[2] / "data" / "cache" / "refs"
_JSON_DIR = _ROOT / "json"
_IMG_DIR = _ROOT / "img"

# 姿态/衣装清单缓存多久算过期（秒）。清单本身几乎不变，给一天。
JSON_TTL = 86400
# 图片几乎永不改（文件名带内容），给一周。
IMG_MAX_AGE = 604800


def _open_url(req: urllib.request.Request, timeout: int = 25):
    """打开 URL，**先尊重系统代理、失败再直连**。

    ⚠️ 为什么不能无脑禁用代理（2026-11-12 用户要求「开源后别人也要能用」）：
      · 本机有个坏掉的 http_proxy → 直连才通（所以一开始写死了禁用代理）；
      · 但**别人**在需要代理才能上 GitHub 的网络里，禁代理就全废了。
      ✅ 正确策略：先按系统设置走（有代理就用代理），失败立刻回退直连。
         两种环境都能用，也不给用户加配置负担。
    """
    # ⚠️ 第一次尝试给**短超时**（6s）：代理挂了的话不该让用户干等 25 秒才回退。
    #    正常有代理且能用的环境，6 秒足够握手 + 响应。
    try:
        return urllib.request.urlopen(req, timeout=min(timeout, 6))
    except Exception:  # noqa: BLE001
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({})).open(req, timeout=timeout)


def _get_json(kind: str, remote: str) -> dict:
    """取上游 JSON：本地有就直读，没有才拉一次并落盘。"""
    _JSON_DIR.mkdir(parents=True, exist_ok=True)
    f = _JSON_DIR / f"{kind}.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    req = urllib.request.Request(GH + remote, headers={"User-Agent": "InfiniteCanvas/1.0"})
    with _open_url(req, timeout=40) as r:
        raw = r.read().decode("utf-8")
    data = json.loads(raw)
    try:
        f.write_text(raw, encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    return data


def _slim_poses(raw: dict) -> dict:
    """只留界面要用的字段（上游 205KB，砍掉 schema/source 等）。"""
    out = []
    for p in raw.get("poses") or []:
        if not isinstance(p, dict):
            continue
        names = p.get("names") or {}
        variants = []
        for v in p.get("variants") or []:
            if not isinstance(v, dict):
                continue
            variants.append({
                "angle": str(v.get("angle") or ""),
                "thumb": str(v.get("thumb") or ""),
                "full": str(v.get("full") or ""),
            })
        out.append({
            "id": str(p.get("id") or ""),
            "no": str(p.get("no") or ""),
            "series": str(p.get("series") or ""),
            "category": str(p.get("category") or ""),
            "name": str(names.get("zh") or names.get("en") or p.get("id") or ""),
            "nameEn": str(names.get("en") or ""),
            "variants": variants,
        })
    return {"total": len(out), "angles": raw.get("angles") or [], "items": out}


def _slim_costumes(raw: dict) -> dict:
    cats = []
    for c in raw.get("categories") or []:
        if not isinstance(c, dict):
            continue
        names = c.get("names") or {}
        cats.append({
            "key": str(c.get("key") or ""),
            "name": str(names.get("zh") or c.get("key") or ""),
            "count": int(c.get("count") or 0),
        })
    out = []
    for it in raw.get("costumes") or []:
        if not isinstance(it, dict):
            continue
        out.append({
            "id": str(it.get("id") or ""),
            "cat": str(it.get("cat") or ""),
            "group": str(it.get("group") or ""),
            "color": str(it.get("color") or ""),
            "main": str(it.get("main") or ""),
            "tags": [str(t) for t in (it.get("tags") or [])][:12],
            "thumb": str(it.get("thumb") or ""),
            "image": str(it.get("image") or ""),
        })
    return {"total": len(out), "categories": cats, "items": out}


@router.get("/atlas")
async def atlas(kind: str = Query("poses", pattern="^(poses|costumes)$")):
    """参考图鉴清单。kind=poses（288 组）/ costumes（1407 套）。"""
    try:
        if kind == "poses":
            data = await asyncio.to_thread(_get_json, "poses", "data/poses.json")
            return _slim_poses(data)
        data = await asyncio.to_thread(_get_json, "costumes", "data/costumes.json")
        return _slim_costumes(data)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"上游取清单失败：{type(e).__name__}: {e}")


@router.post("/import")
async def import_ref(body: dict = Body(...)):
    """把上游图片**直接导入成画布文件**，返回和 `/api/files` 上传一样的结构。

    ⚠️ 为什么要这个接口（用户 2026-11-12：「插入速度太慢，查一下什么原因导致的」）：
      原来的插入是「浏览器 download 523KB PNG → 再 upload 回来」——
      大文件在一来一回上耗掉了绝大部分时间（实测 6~10 秒）。
      ✅ 改由**服务端**取图并直接落盘入库：浏览器只发一个路径字符串，
         图片一次都不经过前端。首次仍要拉上游（约 1~6s），**之后全走本地缓存**（几十毫秒）。
    """
    p = str(body.get("path") or "")
    name = str(body.get("name") or "参考图")
    if ".." in p or p.startswith("/") or "\\" in p or ":" in p or not Path(p).parts:
        raise HTTPException(400, "非法路径")

    f = _IMG_DIR / p
    if f.exists():
        data = f.read_bytes()                      # 本地缓存命中：零网络
    else:
        url = GH + p
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "InfiniteCanvas/1.0"})
            data = await asyncio.to_thread(lambda: _open_url(req, timeout=40).read())
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"上游取图失败：{type(e).__name__}")
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
        except Exception:  # noqa: BLE001
            pass

    suffix = Path(p).suffix.lower() or ".png"
    fid = new_id()
    dest = FILES_DIR / f"{fid}{suffix}"
    dest.write_bytes(data)
    mime = _mime(p)
    execute(
        "INSERT INTO files(id,name,mime,kind,size,path,created_at) VALUES(?,?,?,?,?,?,?)",
        (fid, f"{name}{suffix}", mime, "image", len(data), str(dest), now()),
    )
    row = query_one("SELECT * FROM files WHERE id=?", (fid,))
    return row or {"id": fid, "name": name, "size": len(data)}


@router.get("/img")
async def ref_img(p: str = Query(..., min_length=3)):
    """图片代理：`p` 是仓库内的相对路径，如 `thumbs/xxx.jpg` / `costume/img/xxx.webp`。

    ⚠️ 必须挡住目录穿越：`p` 里出现 `..` 或绝对路径一律拒。
    """
    if ".." in p or p.startswith("/") or "\\" in p or ":" in p or not Path(p).parts:
        raise HTTPException(400, "非法路径")
    hdr = {"Cache-Control": f"public, max-age={IMG_MAX_AGE}"}
    f = _IMG_DIR / p
    if f.exists():
        return FileResponse(f, media_type=_mime(p), headers=hdr)
    url = GH + p
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "InfiniteCanvas/1.0"})
        data = await asyncio.to_thread(lambda: _open_url(req, timeout=30).read())
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"上游取图失败：{type(e).__name__}")
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    except Exception:  # noqa: BLE001
        pass
    return Response(data, media_type=_mime(p), headers=hdr)


def _mime(p: str) -> str:
    low = p.lower()
    if low.endswith(".webp"):
        return "image/webp"
    if low.endswith(".png"):
        return "image/png"
    if low.endswith(".jpg") or low.endswith(".jpeg"):
        return "image/jpeg"
    return "application/octet-stream"
