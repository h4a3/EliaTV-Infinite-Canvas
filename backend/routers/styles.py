"""风格库代理：从公开的 malongan/style-source 画廊取数据并缓存到本地。

为什么不放在前端直接 fetch：
  1. 那个 JSON 有 1MB，且 github.io 的 CORS 不保证；
  2. 桌面端由后端取一次后缓存，前端再打开就很快；
  3. 后端按需裁剪字段，只把界面要用的部分发给前端。
"""
from __future__ import annotations

import asyncio
import json
import urllib.request
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

router = APIRouter(prefix="/api/styles", tags=["styles"])

SRC = "https://malongan.github.io/style-source/data/styles.json"
IMG = "https://malongan.github.io/style-source/images/"
CACHE = Path(__file__).resolve().parents[2] / "data" / "cache" / "styles.json"
# 缩略图本地缓存（用户 2026-11-12：「风格库加载速度太慢了」）。
# ⚠️ 慢的根因不在接口（本地 25ms），而是**307 张缩略图全是 github.io 上的远程图**：
#    实测单张 22KB 也要 0.9~2.8 秒，307 张即使 6 并发也要 45 秒+。
# ✅ 后端代理并落盘：第一次从上游拉一次存本地，之后直读磁盘（毫秒级）。
THUMB_DIR = Path(__file__).resolve().parents[2] / "data" / "cache" / "styles_thumbs"
# id → 上游原图 URL（内部用，不发给前端，免得 JSON 再胖一圈）
THUMB_MAP = Path(__file__).resolve().parents[2] / "data" / "cache" / "styles_thumb_map.json"

# 注：2026-10-18 曾并入过两份本地风格包，现已按用户要求全部移除，**只保留上游**：
#   · styles_anime_film.json（18 条 Lorem Picsum 风景照 + PIL 调色）——
#     那批图只是"好看的照片"，传达不出画风；
#   · styles_handraw.json（yang0/handraw-style 的 FE 国风 / FG 动漫，共 27 条）——
#     观感不错，但用户决定不引入，文件与封面目录、生成脚本均已删除。
# 如需再加，本地包的读取逻辑见 git 历史。

# 分类 slug → 中文名（对齐 LibTV 风格广场的分类）
CATEGORY_ZH = {
    "recommend": "推荐",
    # 上游实际使用的 slug（按出现次数）
    "creative": "创意玩法",
    "vigo_cookbook": "创意玩法",
    "brand_kv": "品牌视觉",
    "e-commerce": "电商营销",
    "ecommerce": "电商营销",
    "social_media": "社媒配图",
    "print": "平面印刷",
    "editorial": "编辑排版",
    "typography": "字体排版",
    "ip_character": "IP 角色",
    "fashion": "时尚大片",
    "travel": "旅行风光",
    "science": "科学科普",
    # 常见别名
    "photo": "摄影写真",
    "portrait": "摄影写真",
    "anime": "动漫游戏",
    "game": "动漫游戏",
    "illustration": "风格插画",
    "graphic": "平面设计",
    "design": "平面设计",
    "architecture": "建筑及室内设计",
    "interior": "建筑及室内设计",
    "merch": "文创周边",
    "novel": "小说推文",
    "film": "影视大片",
}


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


def _fetch_raw() -> dict:
    req = urllib.request.Request(SRC, headers={"User-Agent": "InfiniteCanvas/1.0"})
    with _open_url(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


# id → 上游缩略图 URL（内部映射，单独存盘，不塞进给前端的 JSON）
_thumb_map: dict[str, str] = {}


def _load_thumb_map() -> dict[str, str]:
    global _thumb_map
    if _thumb_map:
        return _thumb_map
    try:
        if THUMB_MAP.exists():
            _thumb_map = json.loads(THUMB_MAP.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        _thumb_map = {}
    return _thumb_map


def _save_thumb_map() -> None:
    try:
        THUMB_MAP.parent.mkdir(parents=True, exist_ok=True)
        THUMB_MAP.write_text(json.dumps(_thumb_map, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _download_bytes(url: str) -> bytes | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "InfiniteCanvas/1.0"})
        with _open_url(req, timeout=20) as r:
            return r.read()
    except Exception:  # noqa: BLE001
        return None


# 预热只跑一次（首次请求清单后自动开始）
_warm_started = False


async def _warm_thumbs(conc: int = 6) -> None:
    """后台把所有缩略图抓到本地（用户 2026-11-12：风格库加载太慢）。

    为什么必须预热而不是"用到再拉"：列表一屏就能看到十几张，
    逐张按需拉 = 用户要点哪里卡哪里。一次性铺完，之后全走磁盘。
    并发 6：再高容易被 github.io 限速。
    """
    _load_thumb_map()
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    todo = [sid for sid in _thumb_map if not (THUMB_DIR / f"{sid}.webp").exists()]
    if not todo:
        return
    sem = asyncio.Semaphore(conc)

    async def one(sid: str) -> None:
        async with sem:
            url = _thumb_map.get(sid)
            if not url:
                return
            data = await asyncio.to_thread(_download_bytes, url)
            if data:
                try:
                    (THUMB_DIR / f"{sid}.webp").write_bytes(data)
                except Exception:  # noqa: BLE001
                    pass

    await asyncio.gather(*[one(s) for s in todo], return_exceptions=True)


def _slim(raw: dict) -> dict:
    """把上游数据结构裁剪成前端需要的形状。"""
    _load_thumb_map()
    items = raw.get("styles") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        items = []

    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        cat = str(it.get("category") or "").strip()
        name = str(it.get("name") or "").strip()
        if not name:
            continue
        sid = str(it.get("id") or it.get("code") or name)
        # 记录原图地址 → 后端代理下载用
        _thumb_map[sid] = str(it.get("preview_webp_thumb") or "") or _abs(it)
        out.append({
            "id": sid,
            "code": str(it.get("code") or ""),
            "name": name,
            "category": CATEGORY_ZH.get(cat.lower(), cat or "其他"),
            "tags": [str(t) for t in (it.get("tags") or [])][:8],
            "summary": str(it.get("summary") or "")[:160],
            "prompt": str(it.get("prompt") or ""),
            "ratio": str(it.get("ratio") or ""),
            "author": str(it.get("source_author") or ""),
            "heat": _num(it.get("number")),
            # 缩略图：走**本地代理**（`/api/styles/thumb/{id}`），不再是远程直连
            "thumb": f"/api/styles/thumb/{sid}",
            "image": str(it.get("preview_webp") or "") or _abs(it),
            # 上游 malongan/style-source 未声明许可证 → 不标商用（用户 2026-10-18 要求）
            "commercial": bool(it.get("commercial")),
            "license": str(it.get("license") or ""),
            "source": "malongan/style-source",
        })
    _save_thumb_map()
    # 按热度降序，让「推荐」有意义
    out.sort(key=lambda s: (-(s["heat"] or 0), s["name"]))
    return {"total": len(out), "styles": out}


def _num(v) -> int:
    """上游的 number 可能是字符串（如 "1.2w" 或 "5825"），统一成整数热度。"""
    if isinstance(v, (int, float)):
        return int(v)
    t = str(v or "").strip().lower()
    if not t:
        return 0
    try:
        if t.endswith("w"):
            return int(float(t[:-1]) * 10000)
        if t.endswith("k"):
            return int(float(t[:-1]) * 1000)
        return int(float(t))
    except Exception:
        return 0


def _abs(it: dict) -> str:
    urls = it.get("preview_urls") or []
    if isinstance(urls, list) and urls:
        return str(urls[0])
    return ""


def _migrate_cache() -> bool:
    """把旧缓存「就地升级」：thumb 从远程 URL 换成本地代理地址。

    ⚠️ 只改字符串、**不发网络请求** —— 这样升级是瞬时的，
       不会因为 github.io 慢而卡在第一次打开。
       顺带把原地址收进 `_thumb_map`，代理路由才知道去哪取图。
    """
    if not CACHE.exists():
        return False
    try:
        data = json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return False
    styles = data.get("styles") or []
    if not styles:
        return False
    _load_thumb_map()
    changed = False
    for it in styles:
        t = str(it.get("thumb") or "")
        sid = str(it.get("id") or "")
        if t.startswith("http") and sid:
            _thumb_map[sid] = t
            it["thumb"] = f"/api/styles/thumb/{sid}"
            changed = True
    if changed:
        _save_thumb_map()
        try:
            CACHE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    return True


def _kick_warm() -> None:
    """首次请求清单后，后台把缩略图全部抓到本地（只启动一次）。"""
    global _warm_started
    if _warm_started:
        return
    _warm_started = True
    try:
        asyncio.create_task(_warm_thumbs())
    except Exception:  # noqa: BLE001
        pass


@router.get("/thumb/{sid}")
async def style_thumb(sid: str):
    """缩略图代理：本地有就直接给（毫秒），没有才去上游拉一次并落盘。"""
    hdr = {"Cache-Control": "public, max-age=604800"}
    f = THUMB_DIR / f"{sid}.webp"
    if f.exists():
        return FileResponse(f, media_type="image/webp", headers=hdr)
    _load_thumb_map()
    url = _thumb_map.get(sid)
    if not url:
        raise HTTPException(404, "没有这张缩略图的记录")
    data = await asyncio.to_thread(_download_bytes, url)
    if not data:
        raise HTTPException(502, "上游取图失败")
    try:
        THUMB_DIR.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    except Exception:  # noqa: BLE001
        pass
    return Response(data, media_type="image/webp", headers=hdr)


@router.get("")
async def list_styles(refresh: int = 0):
    """返回风格清单；默认走本地缓存，refresh=1 时强制重取。"""
    CACHE.parent.mkdir(parents=True, exist_ok=True)

    if not refresh:
        _migrate_cache()          # 旧缓存就地升级（不花网络）
        if CACHE.exists():
            try:
                data = json.loads(CACHE.read_text(encoding="utf-8"))
                _kick_warm()      # 后台补图，不阻塞这次返回
                return data
            except Exception:  # noqa: BLE001
                pass

    try:
        data = _slim(_fetch_raw())
        CACHE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        _kick_warm()
        return data
    except Exception as e:  # 网络失败 → 有缓存就用缓存兜底（打 stale 标记）
        if CACHE.exists():
            try:
                data = json.loads(CACHE.read_text(encoding="utf-8"))
                data["stale"] = True
                return data
            except Exception:
                pass
        return {"total": 0, "styles": [], "error": f"{type(e).__name__}: {e}"}
