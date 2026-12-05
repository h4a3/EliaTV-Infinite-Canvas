# -*- coding: utf-8 -*-
"""外接模型：用户自己接入的第三方 API。

模型分两类：
  · **豆包模型** —— 内置，走本机 hub（Seedream 生图 / Seedance 生视频）
  · **外接模型** —— 用户填 base_url + api_key + model 自己接，统一走
    **OpenAI 兼容协议**（`/images/generations`、`/chat/completions` …）。
    市面上绝大多数厂商与中转站都提供 OpenAI 兼容端点，所以这一种格式
    就能覆盖大部分模型，不需要为每家单独适配。

模型标识约定：外接模型的 id 统一带 `custom:` 前缀，
这样上游只要判断前缀就知道该走 hub 还是走外接 API。
"""
from __future__ import annotations

import asyncio
import base64
import json
import time
import logging
import re
from typing import Any, Dict, List, Optional

import httpx

from . import upstream

from .db import get_setting, new_id, set_setting

_log = logging.getLogger("workbench")

SETTINGS_KEY = "custom_models"
PREFIX = "custom:"

# ── 渠道分层（对齐 BeefTV 的三类渠道）───────────────────────────────
# BeefTV 把来源分成：官方算力渠道 / 个人渠道 / 本地模型渠道。
# 设置页按同样的语义分三块展示，这里的 `tier` 就是那个分层：
#   free  = 免费额度的网关（中转站、免费额度池）
#   local = 跑在本机的服务（Ollama / LM Studio / vLLM）
#   api   = 自己买的 API Key（官方或商业中转）
# ⚠️ 判定**优先用显式写入的 tier**；只有老数据（没有这个字段）才按 base_url 猜。
#    猜错的代价是模型跑到别的板块去，用户会以为"我的模型没了"。
TIER_FREE = "free"
TIER_LOCAL = "local"
TIER_API = "api"
TIERS = (TIER_FREE, TIER_LOCAL, TIER_API)

# 本机/局域网地址 → local
_LOCAL_HINTS = (
    "127.0.0.1", "localhost", "0.0.0.0", "::1",
    "192.168.", "10.", "172.16.", "172.17.", "172.18.", "172.19.",
    "host.docker.internal",
)

# 已知的免费额度网关 → free（老数据迁移时用；新数据由预设分组显式给）
_FREE_HINTS = (
    "agnes-ai.com",       # 项目一直在用的免费池
    "kilocode", "kilo.ai",
    "modelscope",         # ModelScope 每日免费额度
    "openrouter.ai",      # 有 :free 模型
    "generativelanguage.googleapis.com",  # Google AI Studio 免费额度
)


def guess_tier(base_url: str) -> str:
    """只有老数据才走这里：按 base_url 猜分层。"""
    u = (base_url or "").lower()
    if not u:
        return TIER_API
    if any(h in u for h in _LOCAL_HINTS):
        return TIER_LOCAL
    if any(h in u for h in _FREE_HINTS):
        return TIER_FREE
    return TIER_API


def _with_tier(m: Dict[str, Any]) -> Dict[str, Any]:
    """读出来时补齐 tier（老数据没有这个字段）。"""
    t = m.get("tier")
    if t not in TIERS:
        m = {**m, "tier": guess_tier(m.get("base_url") or "")}
    return m


# 画面比例 → 常见尺寸（各家命名不一，这里取 OpenAI 风格的 WxH）
RATIO_SIZE = {
    "1:1": "1024x1024",
    "16:9": "1792x1024",
    "9:16": "1024x1792",
    "4:3": "1024x768",
    "3:4": "768x1024",
    "3:2": "1536x1024",
    "2:3": "1024x1536",
    "21:9": "1792x768",
    "9:21": "768x1792",
}


def is_custom(model: str) -> bool:
    """判断某个模型标识是不是外接模型。"""
    return bool(model) and model.startswith(PREFIX)


def list_models() -> List[Dict[str, Any]]:
    items = get_setting(SETTINGS_KEY, [])
    if not isinstance(items, list):
        return []
    return [_with_tier(dict(m)) for m in items if isinstance(m, dict)]


def save_models(items: List[Dict[str, Any]]) -> None:
    set_setting(SETTINGS_KEY, items)


def find(model: str) -> Optional[Dict[str, Any]]:
    """按 `custom:<id>` 找出外接模型配置。"""
    if not is_custom(model):
        return None
    mid = model[len(PREFIX):]
    for m in list_models():
        if m.get("id") == mid:
            return m
    return None


def add_model(data: Dict[str, Any]) -> Dict[str, Any]:
    items = list_models()
    item = {
        "id": new_id(),
        "name": (data.get("name") or "").strip() or "未命名模型",
        "kind": data.get("kind") or "image",          # image | video
        "base_url": (data.get("base_url") or "").strip().rstrip("/"),
        "api_key": (data.get("api_key") or "").strip(),
        "model": (data.get("model") or "").strip(),
        "note": (data.get("note") or "").strip(),
        # 默认直连：应用自身的 API 调用不该被 WorkBuddy/agent 的环境代理带偏
        "use_env_proxy": bool(data.get("use_env_proxy", False)),
        # 渠道分层：调用方给了就用它，没给就按 base_url 猜（老客户端兼容）
        "tier": (data.get("tier") if data.get("tier") in TIERS
                 else guess_tier((data.get("base_url") or "").strip())),
    }
    items.append(item)
    save_models(items)
    return item


def update_model(mid: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    items = list_models()
    hit = None
    for m in items:
        if m.get("id") == mid:
            for k in ("name", "kind", "base_url", "api_key", "model", "note",
                      "use_env_proxy", "tier"):
                if k in data and data[k] is not None:
                    v = data[k]
                    if k == "tier" and v not in TIERS:
                        continue          # 不认识的 tier 直接忽略，别把模型弄丢
                    m[k] = v.strip() if isinstance(v, str) else v
            if m.get("base_url"):
                m["base_url"] = m["base_url"].rstrip("/")
            hit = m
            break
    if hit:
        save_models(items)
    return hit


def remove_model(mid: str) -> bool:
    items = list_models()
    left = [m for m in items if m.get("id") != mid]
    if len(left) == len(items):
        return False
    save_models(left)
    return True


# ── 调用 ──────────────────────────────────────────────────────────────────


def _headers(cfg: Dict[str, Any]) -> Dict[str, str]:
    h = {"Content-Type": "application/json"}
    key = cfg.get("api_key") or ""
    if key:
        h["Authorization"] = f"Bearer {key}"
    return h


def _decode_image(payload: Dict[str, Any]) -> Optional[str]:
    """从 OpenAI 兼容响应里取出图片：优先 url，其次 b64_json。"""
    data = payload.get("data")
    if isinstance(data, list) and data:
        first = data[0] if isinstance(data[0], dict) else {}
        url = first.get("url") or first.get("image_url")
        if url:
            return str(url)
        b64 = first.get("b64_json") or first.get("b64") or first.get("image_base64")
        if b64:
            raw = re.sub(r"^data:image/\w+;base64,", "", str(b64))
            return "data:image/png;base64," + raw
    # 有些中转直接返回 {"url": "..."} 或 {"images":[...]}
    if payload.get("url"):
        return str(payload["url"])
    imgs = payload.get("images")
    if isinstance(imgs, list) and imgs:
        return str(imgs[0])
    return None


def _is_jimeng(base: str) -> bool:
    """是不是「即梦反代」（zhizinan1997/jimeng-free-api-all）。

    用户 2026-11-12：「jimeng-free-api-all 也可以加进去做成即梦的模型板块」。
    它**完全 OpenAI 兼容**，但参考图的传法和 OpenAI 不同：
      · OpenAI：图生图走 `/images/edits`（multipart，字段名 `image`）
      · 即梦  ：仍是 `/images/generations`，参考图用 **multipart 多文件**（`images` 字段）
    所以识别出来后要换一条分支，否则带参考图会失败。
    识别依据：默认端口 8001 / 域名或路径里带 jimeng。
    """
    u = (base or "").lower()
    return (":8001" in u) or ("jimeng" in u)


def _is_ark(base: str) -> bool:
    """是不是火山方舟（Ark / 豆包官方 API）。

    用户 2026-11-12：「也支持接入火山方舟官方 API」。
    ⚠️ 方舟的图片接口虽然也叫 `/images/generations`（OpenAI 兼容），
       但**参考图的位置不一样**：
         · OpenAI：图生图走另一个端点 `/images/edits`（multipart）
         · 方舟  ：参考图放在 `/images/generations` 的 `image` 字段里（data-url 或 URL）
       所以这里必须按域名分开处理，否则带参考图一定失败。
    """
    u = (base or "").lower()
    return ("volces.com" in u) or ("volcengine" in u) or ("ark.cn-beijing" in u)


async def generate_image(
    cfg: Dict[str, Any],
    prompt: str,
    ratio: str = "1:1",
    ref_images: Optional[List[bytes]] = None,
    timeout: float = 300,
) -> bytes:
    """调外接模型生图，返回图片二进制。

    走 OpenAI 兼容的 `/images/generations`；带参考图时改走 `/images/edits`
    （multipart），两者都是 OpenAI 规范里的端点。
    """
    base = cfg.get("base_url") or ""
    model = cfg.get("model") or ""
    if not base or not model:
        raise ValueError("外接模型缺少 base_url 或 model")

    size = RATIO_SIZE.get(ratio, "1024x1024")
    _log.info("外接生图开始 · %s · %s · model=%s · size=%s%s",
              cfg.get("name") or "?", cfg.get("base_url"), model, size,
              f" · 参考图 {len(ref_images)} 张" if ref_images else "")

    trust_env = bool(cfg.get('use_env_proxy'))
    # 超时分阶段给，不要用单一 timeout：
    #   · connect 20s / write 60s / pool 20s / read 给足 timeout
    # 之前 `timeout=300` 一刀切，read 阶段同样卡 300s：中转站返回 HTTP 200 后
    # 开始吐 3MB 的 b64_json，中途停顿就整体超时。实测同一请求手动读全文只要 42s，
    # 却在 generate_image 里挂到 452s / 647s（ReadTimeout 抛在 _receive_response_body）。
    to = httpx.Timeout(timeout, connect=20.0, read=timeout, write=60.0, pool=20.0)
    # 走统一限流层：撞 429 自动按 Retry-After / 指数退避重试，并有并发闸门。
    # ⚠️ 下面那段 `if r.status_code >= 400:` 的 hint 文案**逐字保留** ——
    #    限流层只负责「重试几次」，错误翻译仍归各调用点自己管（别另起一套）。
    if ref_images and _is_ark(base):
        # ── 火山方舟：参考图塞进 /images/generations 的 image 字段 ──
        # 方舟没有 /images/edits，硬走那个端点必然 404/400。
        # `image` 接受 URL 或 data-url；多张时给数组（Seedream 4.x 支持）。
        import base64 as _b64
        _imgs = ["data:image/png;base64," + _b64.b64encode(b).decode()
                 for b in ref_images[:10]]
        st, payload, _ = await upstream.call(
            f"{base}/images/generations", cfg=cfg, headers=_headers(cfg), timeouts=to,
            idempotent=False,
            json={"model": model, "prompt": prompt, "size": size, "n": 1,
                  "response_format": "url",
                  "image": _imgs[0] if len(_imgs) == 1 else _imgs,
                  # 方舟默认加水印，生成类工具必须关掉
                  "watermark": False},
        )
    elif ref_images and _is_jimeng(base):
        # ── 即梦反代：仍走 /images/generations，参考图用 multipart 多文件 ──
        files = [("images", (f"ref{i}.png", b, "image/png"))
                 for i, b in enumerate(ref_images[:10])]
        form = {"model": model, "prompt": prompt, "size": size, "n": "1"}
        st, payload, _ = await upstream.call(
            f"{base}/images/generations", cfg=cfg, data=form, files=files,
            headers=_headers(cfg), timeouts=to, idempotent=False)
    elif ref_images:
        # 图生图：OpenAI 的 /images/edits（multipart）
        files = [("image", (f"ref{i}.png", b, "image/png"))
                 for i, b in enumerate(ref_images)]
        form = {"model": model, "prompt": prompt, "size": size, "n": "1"}
        st, payload, _ = await upstream.call(
            f"{base}/images/edits", cfg=cfg, data=form, files=files,
            headers=_headers(cfg), timeouts=to,
            # 付费生成 = 非幂等：5xx / 响应中断都不重试，避免重复扣费
            idempotent=False)
    else:
        st, payload, _ = await upstream.call(
            f"{base}/images/generations", cfg=cfg, headers=_headers(cfg), timeouts=to,
            idempotent=False,
            # response_format=url：让中转站别再把 3MB 的 b64 塞进响应体。
            # 有些中转会忽略这个参数（仍同时返回 url + b64），下面 decode 优先取 url，
            # 两种情况都能走通，而且 url 情形响应体只有几 KB。
            json={"model": model, "prompt": prompt, "size": size, "n": 1,
                  "response_format": "url",
                  # 方舟默认打水印；其它 OpenAI 兼容中转会忽略这个字段，无害
                  **({"watermark": False} if _is_ark(base) else {})},
        )
    if st >= 400:
        # 把上游错误翻译成人话，别只丢一个 403/502
        detail = payload if isinstance(payload, str) else json.dumps(payload)[:300]
        hint = ""
        low = detail.lower()
        # ⚠️⚠️ **模型不支持图生图**（用户 2026-10-19 实测报障）。
        #   实测（直接打上游）：agnes-image-2.5-flash
        #     · 文生图 `/images/generations` → **200 出图** ✓
        #     · 图生图 `/images/edits`        → **503 no available server** ✗
        #   也就是说这个模型**只能文生图**，一挂参考图就失败。
        #   上游那句 `invalid character '·' in numeric literal` 是它的**网关内部报错**
        #   （中转把异常堆栈塞进了字段），用户完全看不懂该改什么。
        # ✅ 这里翻译成**明确可行动**的中文：告诉用户去掉参考图 / 换一个支持图生图的模型。
        if ("no available server" in low or "numeric literal" in low
                or "invalid character" in low or "serviceunavailable" in low):
            hint = ("（该模型**不支持图生图**（带参考图会失败）。"
                    "请去掉参考图改成文生图，或换一个支持图生图的模型）")
        elif "insufficient balance" in low or "billing" in low:
            hint = "（账户余额不足，请去充值）"
        elif "model_not_found" in low or "not supported" in low:
            hint = "（模型名不对，检查该 key 实际可用的模型）"
        elif st == 401:
            hint = "（API Key 无效或已过期）"
        elif st == 429:
            hint = "（触发限流，已自动重试到次数上限）"
        elif st == 404:
            hint = "（该中转没有这个端点，可能不支持视频生成）"
        _log.error("外接生图失败 · %s · HTTP %s%s · %s",
                   model, st, hint, detail[:180])
        raise ValueError(f"上游返回 HTTP {st}{hint}：{detail}")
    if not isinstance(payload, (dict, list)):
        raise ValueError(f"上游返回的不是 JSON：{str(payload)[:200]}")

    got = _decode_image(payload)
    _log.info("外接生图返回 · %s · %s", model, (got or "无图片")[:90])
    if not got:
        raise ValueError(f"外接模型未返回图片：{json.dumps(payload, ensure_ascii=False)[:200]}")

    if got.startswith("data:"):
        return base64.b64decode(got.split(",", 1)[1])

    # 走 url：图片本体单独下载，失败时重试（图片站偶发 5xx 很常见）
    # 走交付可靠性层：idle 检测（慢但有进展不误杀）+ 有限重试 + 明确的重试指引
    from .delivery import DeliveryError, fetch_bytes, paid_error
    last: Optional[Exception] = None
    for attempt in range(3):
        try:
            data = await fetch_bytes(got, timeout=90, idle_timeout=45,
                                     trust_env=bool(cfg.get("use_env_proxy")))
            _log.info("外接生图下载完成 · %s · %d 字节", model, len(data))
            return data
        except DeliveryError as exc:  # noqa: BLE001
            last = exc
            _log.warning("外接生图下载失败 · %s · 第 %d/3 次：%s", model, attempt + 1, exc)
    raise ValueError(paid_error("download_failed", f"{type(last).__name__}: {str(last)[:150]}"))


async def _ark_video(
    cfg: Dict[str, Any], prompt: str, ref_image: Optional[bytes],
    timeout: float,
) -> Dict[str, Any]:
    """火山方舟 Seedance 生视频（官方异步任务接口）。

    接口形态（2026-11 官方文档）：
      创建  POST {base}/contents/generations/tasks
            body {model, content:[{type:"text",text}, {type:"image_url",image_url:{url}}]}
            → {"id": "cgt-xxx"}
      查询  GET  {base}/contents/generations/tasks/{id}
            → {"status":"queued|running|succeeded|failed", "content":{"video_url":...}}
    ⚠️ 参数（时长/比例）**写在 prompt 文本里**，用 `--ratio 16:9 --dur 5` 这种后缀，
       这是方舟的约定，不是 body 字段。
    """
    import asyncio as _aio
    import base64 as _b64

    base = (cfg.get("base_url") or "").rstrip("/")
    model = cfg.get("model") or ""
    headers = {**_headers(cfg), "Content-Type": "application/json"}

    content: List[Dict[str, Any]] = [{"type": "text", "text": prompt}]
    if ref_image:
        content.append({"type": "image_url", "image_url": {
            "url": "data:image/png;base64," + _b64.b64encode(ref_image).decode()}})

    st, payload, _ = await upstream.call(
        f"{base}/contents/generations/tasks", cfg=cfg, headers=headers,
        timeouts=httpx.Timeout(timeout, connect=20.0, read=60.0, write=60.0, pool=20.0),
        idempotent=False,
        json={"model": model, "content": content},
    )
    if st >= 400:
        raise ValueError(f"方舟创建视频任务失败（HTTP {st}）：{str(payload)[:300]}")
    task_id = str((payload or {}).get("id") or "")
    if not task_id:
        raise ValueError(f"方舟没有返回任务号：{str(payload)[:300]}")

    # 轮询：方舟视频一般 1~5 分钟，这里按总超时兜住
    deadline = _aio.get_running_loop().time() + timeout
    last = ""
    while True:
        if _aio.get_running_loop().time() > deadline:
            raise ValueError(f"方舟视频超时（{int(timeout)}s），任务 {task_id} 可能仍在跑")
        await _aio.sleep(5)
        st2, p2, _ = await upstream.call(
            f"{base}/contents/generations/tasks/{task_id}", cfg=cfg, headers=headers,
            timeouts=httpx.Timeout(30, connect=10.0, read=30.0),
            idempotent=True, method="GET",
        )
        if st2 >= 400:
            continue
        d = p2 or {}
        last = str(d.get("status") or "")
        if last == "succeeded":
            url = ((d.get("content") or {}).get("video_url")
                   or (d.get("content") or {}).get("url") or "")
            if not url:
                raise ValueError(f"方舟视频成功但没有地址：{json.dumps(d)[:300]}")
            return {"url": str(url)}
        if last in ("failed", "cancelled"):
            err = (d.get("error") or {})
            raise ValueError(f"方舟视频生成失败：{err.get('message') or err or last}")


async def _jimeng_video(
    cfg: Dict[str, Any], prompt: str, ref_image: Optional[bytes],
    timeout: float,
) -> Dict[str, Any]:
    """即梦反代生视频：走 OpenAI 风格的 `/v1/chat/completions`。

    ⚠️ 即梦把「视频生成」也做成了对话（model 用 `jimeng-video-*`）：
       非流式请求，结果 URL 混在 `choices[0].message.content` 的文本里，
       所以必须**从文本里抠链接**，不能指望结构化字段。
    """
    import base64 as _b64
    import re as _re

    base = (cfg.get("base_url") or "").rstrip("/")
    model = cfg.get("model") or ""
    headers = {**_headers(cfg), "Content-Type": "application/json"}

    content: Any = prompt
    if ref_image:
        content = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {
                "url": "data:image/png;base64," + _b64.b64encode(ref_image).decode()}},
        ]
    st, payload, _ = await upstream.call(
        f"{base}/chat/completions", cfg=cfg, headers=headers,
        timeouts=httpx.Timeout(timeout, connect=20.0, read=timeout, write=60.0, pool=20.0),
        idempotent=False,
        json={"model": model, "messages": [{"role": "user", "content": content}],
              "stream": False},
    )
    if st >= 400:
        raise ValueError(f"即梦生视频失败（HTTP {st}）：{str(payload)[:300]}")

    text = ""
    try:
        ch = ((payload or {}).get("choices") or [{}])[0]
        msg = ch.get("message") or {}
        text = str(msg.get("content") or "")
    except Exception:  # noqa: BLE001
        text = str(payload)[:500]

    # 先找明确的视频后缀，再退化成任意 http 链接
    m = _re.search(r"https?://[^\s)\"']+\.(?:mp4|mov|webm|m4v)", text, _re.I)
    if not m:
        m = _re.search(r"https?://[^\s)\"']+", text)
    if not m:
        raise ValueError(f"即梦没有返回视频地址：{text[:300]}")
    return {"url": m.group(0)}


async def generate_video(
    cfg: Dict[str, Any],
    prompt: str,
    ref_image: Optional[bytes] = None,
    timeout: float = 600,
) -> Dict[str, Any]:
    """调外接模型生视频（2026-10-21 实测 AgnesAI 这一家后重写）。

    ⚠️ 生视频**没有统一的 OpenAI 规范**，各厂商差异很大。这里按实测把两种
    常见形态都兼容上：

    A. **AgnesAI 形态**（实测 apihub.agnes-ai.com）：
       `POST {base}/videos`  body {model, prompt, mode:"text"}
       → 异步返回任务号 → `GET {base}/videos/{id}` 轮询 → 完成后带视频地址
       （队列满时返回 503 `video_queue_full`）
    B. **通用形态**：`POST {base}/videos/generations` → 直接返回 {data:[{url}]}

    返回统一成 {"url": "<视频地址>"}，调用方（routers/generate.py）照旧取 url。
    """
    base = (cfg.get("base_url") or "").rstrip("/")
    model = cfg.get("model") or ""
    if not base or not model:
        raise ValueError("外接模型缺少 base_url 或 model")

    # ── 按渠道分流（用户 2026-11-12：方舟 / 即梦 都要能生视频）──
    # 这两家的视频接口都不兼容下面那套「AgnesAI / 通用」形态，必须先单独处理。
    if _is_ark(base):
        return await _ark_video(cfg, prompt, ref_image, timeout)
    if _is_jimeng(base):
        return await _jimeng_video(cfg, prompt, ref_image, timeout)

    trust_env = bool(cfg.get("use_env_proxy"))
    headers = _headers(cfg)

    body: Dict[str, Any] = {"model": model, "prompt": prompt, "mode": "text"}
    if ref_image:
        # 参考图 / 首帧图：只发 `image`（data URL 格式）
        #
        # ⚠️⚠️ 2026-10-22 **删掉了 `first_frame_image`**（用户实测 agnes-video-2.5 报 400：
        #   "first frame image is not an allowed request field"
        #   data: {"param": "first_frame_image"}）
        # 之前为了「兼容不同家接口」把两种格式都发（image=data URL、
        # first_frame_image=裸 base64），但严格的上游会**直接拒收整个请求**，
        # 400 掉所有带参考图的生成。
        # ✅ 首帧图照样能传（走 image 字段）；只是不再兼容「只认 first_frame_image」的接口。
        #    万一以后真遇到那种接口，再按上游文档单独加回来。
        #
        # ⚠️ 另外：**不要在这里自动降级模型**（用户要求降级前先问）——
        #    上游报 403 insufficient_user_quota 是**账户余额不足**，不是模型问题，
        #    降级也解决不了（低级模型同样要钱），该做的是提示用户充值。
        b64 = base64.b64encode(ref_image).decode()
        body["image"] = "data:image/png;base64," + b64

    # ── A. AgnesAI 形态：POST /videos（异步 + 轮询）────────────────────────
    try:
        st, payload, _ = await upstream.call(
            f"{base}/videos", cfg=cfg, headers=headers,
            json=body, timeout=min(timeout, 120),
            # 付费生成 = 非幂等：5xx / 响应中断都不重试
            idempotent=False)
    except Exception as exc:  # noqa: BLE001
        st, payload = 0, {"error": str(exc)}

    if st == 200:
        url = _extract_video_url(payload)
        if url:
            return {"url": url, "raw": payload}
        task_id = _extract_task_id(payload)
        if task_id:
            return await _poll_video_task(base, task_id, cfg, headers, timeout)
        return {"raw": payload}

    if st == 503:
        detail = _err_text(payload)
        if "queue" in detail.lower():
            raise ValueError("上游视频队列已满，请稍后重试（上游返回：503 队列满）")
    if st == 404:
        # 这家没有 /videos → 退到通用形态 B
        st2, payload2, _ = await upstream.call(
            f"{base}/videos/generations", cfg=cfg, headers=headers,
            json={"model": model, "prompt": prompt}, timeout=min(timeout, 120),
            idempotent=False)
        if st2 < 400:
            url = _extract_video_url(payload2)
            if url:
                return {"url": url, "raw": payload2}
            task_id = _extract_task_id(payload2)
            if task_id:
                return await _poll_video_task(base, task_id, cfg, headers, timeout)
            return {"raw": payload2}
        detail = _err_text(payload2)
        if st2 == 404:
            raise ValueError(
                "上游返回 HTTP 404（该中转既没有 /videos 也没有 /videos/generations，"
                "不支持这种视频模型）：" + detail)
        if st2 == 503 and "queue" in detail.lower():
            raise ValueError("上游视频队列已满，请稍后重试（上游返回：503 队列满）")
        raise ValueError(f"上游返回 HTTP {st2}：{detail}")

    detail = _err_text(payload)
    if st == 429:
        raise ValueError(f"上游返回 HTTP 429（触发限流，已自动重试到次数上限）：{detail}")
    raise ValueError(f"上游返回 HTTP {st}：{detail}")


def _err_text(payload: Any) -> str:
    """把上游的错误体压成一行可读文字。"""
    if isinstance(payload, str):
        return payload[:300]
    try:
        return json.dumps(payload, ensure_ascii=False)[:300]
    except Exception:  # noqa: BLE001
        return str(payload)[:300]


def _extract_video_url(payload: Any) -> str:
    """从各种返回结构里找视频地址。"""
    if not isinstance(payload, dict):
        return ""
    for key in ("video_url", "url", "output_url", "result_url"):
        v = payload.get(key)
        if isinstance(v, str) and v.startswith("http"):
            return v
        if isinstance(v, dict):
            u = v.get("url") or v.get("video_url")
            if isinstance(u, str) and u.startswith("http"):
                return u
    data = payload.get("data")
    if isinstance(data, list) and data:
        d0 = data[0]
        if isinstance(d0, dict):
            for key in ("video_url", "url", "output_url"):
                v = d0.get(key)
                if isinstance(v, str) and v.startswith("http"):
                    return v
    if isinstance(data, dict):
        return _extract_video_url(data)
    for key in ("output", "result", "videos"):
        v = payload.get(key)
        if isinstance(v, list) and v and isinstance(v[0], dict):
            u = v[0].get("url") or v[0].get("video_url")
            if isinstance(u, str) and u.startswith("http"):
                return u
    return ""


def _extract_task_id(payload: Any) -> str:
    """从各种返回结构里找任务号（异步生成）。"""
    if not isinstance(payload, dict):
        return ""
    for key in ("task_id", "id", "video_id", "request_id", "job_id"):
        v = payload.get(key)
        if isinstance(v, (str, int)) and str(v):
            return str(v)
    data = payload.get("data")
    if isinstance(data, dict):
        return _extract_task_id(data)
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return _extract_task_id(data[0])
    return ""


async def _poll_video_task(
    base: str, task_id: str, cfg: Dict[str, Any],
    headers: Dict[str, str], timeout: float,
) -> Dict[str, Any]:
    """轮询 GET {base}/videos/{id} 直到出结果（AgnesAI 形态是异步的）。"""
    deadline = time.time() + max(30.0, timeout)
    last: Any = {}
    while time.time() < deadline:
        await asyncio.sleep(6)
        try:
            st, payload, _ = await upstream.call(
                f"{base}/videos/{task_id}", cfg=cfg, headers=headers,
                timeout=30, method="GET")
        except Exception as exc:  # noqa: BLE001
            last = {"error": str(exc)}
            continue
        if st >= 400:
            last = payload
            continue
        last = payload
        url = _extract_video_url(payload)
        if url:
            return {"url": url, "raw": payload}
        status = ""
        if isinstance(payload, dict):
            status = str(payload.get("status") or payload.get("state") or "").lower()
        if status in ("failed", "error", "cancelled", "canceled"):
            raise ValueError(f"上游生成失败：{_err_text(payload)}")
    raise ValueError(
        f"等待上游视频超时（{int(timeout)}s，任务 {task_id} 仍未完成）：{_err_text(last)}")


# ── 自动检测 / 批量导入 ────────────────────────────────────────────────
# 用途：接一家新中转时，手填模型名极易写错（今天就踩过：填 gpt-image-2.5
# 实际是 gpt-image-2.5-flare）。这里直接调标准的 GET {base}/v1/models，
# 把该 key 真正能用的模型列出来，按用途分类后可一键批量导入。

_IMAGE_HINTS = ("image", "flux", "nano", "banana", "dall", "sdxl", "sd3",
                "idream", "recraft", "cogview", "qwen-image")
_VIDEO_HINTS = ("sora", "veo", "kling", "hailuo", "runway", "luma",
                 "video", "wan", "pixverse", "vidu")
_AUDIO_HINTS = ("tts", "speech", "audio", "voice", "whisper", "talking",
                "cosyvoice", "fish-speech", "elevenlabs")


def guess_kind(model_id: str) -> str:
    """按模型名猜用途：image / video / audio / chat。

    ⚠️ 顺序有讲究：先判 audio 再判 image/chat。像 "gpt-4o-audio-preview"
    含 "audio" 但也是对话模型；"tts-1" 不含 image/video 但含 "tts"。
    """
    m = (model_id or "").lower()
    if any(k in m for k in _VIDEO_HINTS):
        return "video"
    if any(k in m for k in _IMAGE_HINTS):
        return "image"
    # 明确的 TTS/语音模型归audio；含 "audio" 但带对话特征的仍归 chat
    if any(k in m for k in ("tts", "speech", "voice", "cosyvoice", "fish-speech",
                            "elevenlabs")):
        return "audio"
    return "chat"


async def fetch_remote_models(cfg: Dict[str, Any], timeout: float = 25) -> Dict[str, Any]:
    """调上游 /v1/models，返回 {ok, models:[{id, kind, name}], error}。

    失败不抛异常 —— 返回 error 字段，由调用方决定怎么提示。
    """
    base = (cfg.get("base_url") or "").rstrip("/")
    if not base:
        return {"ok": False, "models": [], "error": "缺少 Base URL"}
    headers: Dict[str, str] = {"Accept": "application/json"}
    key = cfg.get("api_key") or ""
    if key:
        headers["Authorization"] = f"Bearer {key}"
    trust_env = bool(cfg.get("use_env_proxy"))
    try:
        # 读模型清单：**max_retry=0 不重试** —— GET /models 无副作用，
        # 而且用户点「检测」时希望立刻知道失败原因，不该等退避。
        st, data, _ = await upstream.call(
            f"{base}/models", headers=headers, method="GET",
            cfg={**cfg, "max_retry": 0}, timeout=timeout)
        if st >= 400:
            msg = data if isinstance(data, str) else json.dumps(data)[:200]
            return {"ok": False, "models": [], "error": f"HTTP {st}：{msg}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "models": [], "error": f"{type(exc).__name__}: {str(exc)[:200]}"}

    raw = data.get("data") if isinstance(data, dict) else data
    if not isinstance(raw, list):
        return {"ok": False, "models": [], "error": f"响应里没有模型列表：{str(data)[:200]}"}

    out: List[Dict[str, Any]] = []
    seen = set()
    for it in raw:
        if isinstance(it, str):
            mid = it
        elif isinstance(it, dict):
            mid = it.get("id") or it.get("model") or ""
        else:
            continue
        mid = str(mid).strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        out.append({"id": mid, "kind": guess_kind(mid), "name": mid})
    return {"ok": True, "models": out, "error": ""}


def _norm_base(url: str) -> str:
    """归一化 Base URL，用于「是不是同一家」的比较。

    DeepSeek 官方文档写 https://api.deepseek.com，用户在设置里常填
    https://api.deepseek.com/v1；两者是同一家，不归一化就会把同一批模型
    导入两遍（去重是按 base_url 精确匹配的）。
    """
    u = (url or "").strip().rstrip("/")
    u = re.sub(r"/v\d+$", "", u)
    return u.lower()


def import_models(cfg: Dict[str, Any], wanted: List[Dict[str, Any]],
                  skip_existing: bool = True) -> Dict[str, Any]:
    """把检测到的模型批量写进账号池。返回 {added, skipped, ids}。"""
    nb = _norm_base(cfg.get("base_url") or "")
    have = {m.get("model") for m in list_models()
            if _norm_base(m.get("base_url") or "") == nb}
    added, skipped, ids = 0, 0, []
    for it in wanted:
        mid = str(it.get("id") or "").strip()
        if not mid:
            continue
        if skip_existing and mid in have:
            skipped += 1
            continue
        kind = it.get("kind") or guess_kind(mid)
        item = add_model({
            "name": mid,
            "kind": kind,
            "base_url": cfg.get("base_url"),
            "api_key": cfg.get("api_key"),
            "model": mid,
            "note": it.get("note") or "自动检测导入",
        })
        # 同一批里重名的模型也要挡住：have 是循环外的快照，不更新会重复导入
        have.add(mid)
        added += 1
        ids.append(item.get("id"))
    return {"added": added, "skipped": skipped, "ids": ids}


async def generate_audio(
    cfg: Dict[str, Any],
    text: str,
    voice: str = "",
    response_format: str = "mp3",
    speed: float | None = None,
    plugin_id: str = "",
    timeout: float = 180,
) -> tuple[bytes, str]:
    """语音合成，返回 (音频字节, mimeType)。

    优先走**协议插件**（声明式，新增 TTS 供应商只写 manifest）；
    没有配置插件时退回 OpenAI 兼容的 `POST /audio/speech`。
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("要朗读的文本不能为空")

    base = (cfg.get("base_url") or "").rstrip("/")
    if not base:
        raise ValueError("外接模型缺少 base_url")
    headers = {"Content-Type": "application/json"}
    key = cfg.get("api_key") or ""
    if key:
        headers["Authorization"] = f"Bearer {key}"
    trust_env = bool(cfg.get("use_env_proxy"))

    # ── 走协议插件 ──
    if plugin_id:
        from . import protocol_plugins as pp
        try:
            manifest = pp.get(plugin_id)
        except pp.PluginError:
            manifest = None
        if manifest:
            req = pp.build_request(manifest, {"apiKey": key}, {
                "model": cfg.get("model") or "",
                "prompt": text,
                "voice": voice,
                "responseFormat": response_format,
                "speed": speed,
                "providerOptions": {},
            })
            req["headers"].update(headers)
            to = httpx.Timeout(timeout, connect=20.0, read=timeout, write=60.0, pool=20.0)
            # 协议插件：URL / method 都来自用户写的 manifest，所以原样传给限流层，
            # 只加 429 退避 + 并发闸门，解析仍由 pp.parse_response 负责（二进制）。
            st, _raw, _h = await upstream.call(
                req["url"], cfg=cfg, headers=req["headers"],
                method=req.get("method") or "POST", json=req.get("json"),
                timeouts=to, parse_json=False)
            if st >= 400:
                raise _provider_error((st, _raw, _h))
            out = pp.parse_response(manifest, _raw)
            data = out.get("binary")
            if not data:
                raise ValueError(f"{plugin_id} 未返回音频：{str(out)[:200]}")
            _log.info("音频生成成功（插件 %s）· %s · %d 字节", plugin_id, cfg.get("model"), len(data))
            return data, out.get("mimeType") or "audio/mpeg"

    # ── 兜底：OpenAI 兼容 /audio/speech ──
    body = {"model": cfg.get("model") or "", "input": text,
            "voice": voice or "alloy", "response_format": response_format or "mp3"}
    if speed:
        body["speed"] = speed
    to = httpx.Timeout(timeout, connect=20.0, read=timeout, write=60.0, pool=20.0)
    # ⚠️ TTS 返回**二进制音频**，不是 JSON —— 所以要 `parse_json=False`，
    #    否则会把音频当 JSON 解析、抛一个莫名其妙的解码错误。
    st, data, hdrs = await upstream.call(
        f"{base}/audio/speech", cfg=cfg, headers=headers, json=body,
        timeouts=to, parse_json=False)
    if st >= 400:
        raise _provider_error_text(st, hdrs, data)
    if not data:
        raise ValueError("上游返回了空的音频内容")
    # 上游出错时可能仍返回 200 + JSON
    if data[:1] == b"{":
        try:
            err = json.loads(data.decode("utf-8", "replace"))
            raise ValueError(f"上游返回错误：{json.dumps(err, ensure_ascii=False)[:200]}")
        except ValueError:
            raise
        except Exception:  # noqa: BLE001
            pass
    _log.info("音频生成成功 · %s · %d 字节", cfg.get("model"), len(data))
    return data, f"audio/{response_format or 'mpeg'}"


def _provider_error(r: "httpx.Response" | tuple) -> ValueError:
    """把上游HTTP 错误翻译成人话。

    ⚠️ 兼容两种入参：改走限流层之后拿不到 `Response` 对象了，
    限流层返回的是 `(status, payload, headers)` 三元组。
    两种都支持 → 各调用点的错误文案**逐字不变**，不会因为换了调用方式改提示。
    """
    if isinstance(r, tuple):
        status, payload, _headers = r
        detail = payload if isinstance(payload, str) else json.dumps(payload)[:300]
    else:
        status = r.status_code
        detail = r.text[:300]
    low = detail.lower()
    hint = ""
    if "insufficient balance" in low or "billing" in low:
        hint = "（账户余额不足，请去充值）"
    elif status == 401:
        hint = "（API Key 无效或已过期）"
    elif status == 429:
        hint = "（触发限流，已自动重试到次数上限）"
    elif status == 404:
        hint = "（该中转没有音频端点，可能不支持语音合成）"
    _log.error("上游返回 HTTP %s%s · %s", status, hint, detail[:180])
    return ValueError(f"上游返回 HTTP {status}{hint}：{detail}")


def _provider_error_text(status: int, _headers: dict, payload: Any) -> ValueError:
    """限流层返回三元组时的快捷写法（headers 目前没用到，先留着对齐接口）。"""
    return _provider_error((status, payload, _headers))


async def chat_once(cfg: Dict[str, Any], prompt: str,
                    timeout: float = 90,
                    images: Optional[List[Dict[str, str]]] = None,
                    max_tokens: int = 2048) -> str:
    """调 /chat/completions 拿一段文本。

    images 传 OpenAI 兼容的多模态格式 [{name, mime, b64}]（可选），
    有图时按 vision 消息体发；这是外接对话模型在文本节点里的唯一入口。
    """
    base = (cfg.get("base_url") or "").rstrip("/")
    model = cfg.get("model") or ""
    if not base or not model:
        raise ValueError("外接模型缺少 base_url 或 model")
    headers = {"Content-Type": "application/json"}
    key = cfg.get("api_key") or ""
    if key:
        headers["Authorization"] = f"Bearer {key}"

    if images:
        parts: List[Dict[str, Any]] = []
        for img in images:
            mime = img.get("mime") or "image/png"
            b64 = img.get("b64") or ""
            if not b64:
                continue
            parts.append({"type": "image_url",
                          "image_url": {"url": f"data:{mime};base64,{b64}"}})
        parts.append({"type": "text", "text": prompt})
        content: Any = parts
    else:
        content = prompt

    # 走统一限流层（429 自动退避重试 + 并发闸门）
    st, data, _ = await upstream.call(
        f"{base}/chat/completions", cfg=cfg, headers=headers, timeout=timeout,
        json={
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens,
        })
    if st >= 400:
        detail = data if isinstance(data, str) else json.dumps(data)[:200]
        low = (detail or "").lower()
        hint = ""
        if "insufficient balance" in low:
            hint = "（账户余额不足，请去充值）"
        elif "unsupported" in low or "not support" in low:
            hint = "（该模型可能不支持图片多模态）"
        elif st == 429:
            hint = "（触发限流，已自动重试到次数上限）"
        _log.error("custom chat 失败 %s -> HTTP %s %s", model, st, detail[:200])
        raise ValueError(f"上游返回 HTTP {st}{hint}：{detail[:200]}")
    _log.info("custom chat 成功 %s", model)
    try:
        return str(data["choices"][0]["message"]["content"])
    except Exception:
        return str(data)[:200]
