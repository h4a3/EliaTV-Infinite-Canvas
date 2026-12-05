# -*- coding: utf-8 -*-
"""配置自检：一次点清「现在这套配置能不能正常出活」。

为什么需要：
    节点画布的失败模式很隐蔽 —— 模型没配好不会报错，表现是点了生成没反应、
    或者某个节点类型永远转圈。用户第一次启动时根本不知道该先配哪个。
    这里把「节点能不能用」翻译成一张检查表：每种节点是否有可用模型、
    本地服务是否真的在跑、Skill 文件是否还在、前端是否构建过。

检查项的判定原则：
  · `ok`   能用，不用管
  · `warn` 能跑但有隐患（比如豆包只有一个账号、免费模型没测过）
  · `fail` 这条路一定走不通（比如视频节点一个模型都没有）

⚠️ **不主动消耗额度**：外接模型只校验配置完整性；只有 `tier=local` 的
（跑在本机、不花钱）才真发一次请求探测。
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List

import httpx

from . import custom_models
from .db import query_one

LOCAL_PROBE_TIMEOUT = 2.5


def _item(id: str, label: str, status: str, detail: str, hint: str = "") -> Dict[str, Any]:
    return {"id": id, "label": label, "status": status, "detail": detail, "hint": hint}


def _models_by_kind() -> Dict[str, List[dict]]:
    out: Dict[str, List[dict]] = {"chat": [], "image": [], "video": [], "audio": []}
    for m in custom_models.list_models():
        k = m.get("kind") or "image"
        out.setdefault(k, []).append(m)
    return out


async def _probe_local(base_url: str) -> Dict[str, Any]:
    """本机服务探活：GET {base}/models，2.5 秒超时。

    ⚠️ 必须绕代理 —— 本机 http_proxy 会把 127.0.0.1 也劫持走，
    表现是「明明开着 Ollama 却报连不上」（这个坑踩过很多次）。
    """
    url = base_url.rstrip("/") + "/models"
    try:
        async with httpx.AsyncClient(timeout=LOCAL_PROBE_TIMEOUT, trust_env=False) as c:
            r = await c.get(url)
        if r.status_code < 400:
            n = len((r.json() or {}).get("data") or [])
            return {"ok": True, "detail": f"可连接，{n} 个模型"}
        return {"ok": False, "detail": f"HTTP {r.status_code}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "detail": f"{type(exc).__name__}: {str(exc)[:80]}"}


async def run_selfcheck(hub_state: Dict[str, Any] | None = None,
                        default_models: Dict[str, Any] | None = None) -> Dict[str, Any]:
    items: List[Dict[str, Any]] = []
    by_kind = _models_by_kind()

    # ── 1. 数据库 ────────────────────────────────────────────────
    try:
        row = query_one("SELECT count(*) AS n FROM canvases")
        items.append(_item("db", "本地数据库", "ok", f"{row['n']} 个画布"))
    except Exception as exc:  # noqa: BLE001
        items.append(_item("db", "本地数据库", "fail",
                           f"{type(exc).__name__}: {exc}", "数据库打不开，整个工作台都会异常"))

    # ── 2. 豆包渠道（BeefTV 里的「官方算力渠道」）──────────────────
    accounts = (hub_state or {}).get("accounts") or []
    logged = [a for a in accounts if a.get("logged_in")]
    usable = [a for a in accounts
              if a.get("logged_in") and (a.get("img_available") or a.get("available"))]
    if not logged:
        items.append(_item("doubao", "豆包渠道", "fail",
                           "没有已登录的豆包账号",
                           "到「免费模型与本地部署」上方点「扫码添加」登录一次；"
                           "豆包是唯一不需要花钱的生图 / 视频通道"))
    elif not usable:
        items.append(_item("doubao", "豆包渠道", "warn",
                           f"{len(logged)} 个账号，但当前都不可用（额度用尽 / 冷却中）",
                           "换一天再试，或再登录一个账号"))
    else:
        items.append(_item("doubao", "豆包渠道", "ok",
                           f"{len(usable)}/{len(logged)} 个账号可用"))

    # ── 3. 各节点类型能不能出活 ─────────────────────────────────
    node_rows = [
        ("text", "文本节点", "chat", "文本节点需要一个对话模型（豆包识图 / DeepSeek / 外接对话模型）"),
        ("image", "图片节点", "image", "在「免费模型与本地部署」或「API 导入的模型」里加一个生图模型"),
        ("video", "视频节点", "video", "视频节点只能走豆包（Seedance）或外接视频模型"),
        ("audio", "音频节点", "audio", "音频节点需要一个 kind=audio 的外接模型"),
    ]
    for nid, label, kind, hint in node_rows:
        has_doubao = kind in ("image", "video") and bool(usable)
        cnt = len(by_kind.get(kind) or [])
        if has_doubao and cnt:
            items.append(_item(f"node-{nid}", label, "ok", f"豆包 + {cnt} 个外接模型"))
        elif has_doubao:
            items.append(_item(f"node-{nid}", label, "ok", "豆包"))
        elif cnt:
            items.append(_item(f"node-{nid}", label, "ok", f"{cnt} 个外接模型"))
        elif kind == "audio":
            # 音频节点本来就只有外接模型能用，没配属于「没用到就别配」
            items.append(_item(f"node-{nid}", label, "warn", "没有音频模型", hint))
        elif kind == "chat" and logged:
            items.append(_item(f"node-{nid}", label, "ok", "豆包识图可用"))
        else:
            items.append(_item(f"node-{nid}", label, "fail", "没有可用模型", hint))

    # ── 4. 外接模型：配置完整性 + 本机服务探活 ────────────────────
    bad_cfg = [m for m in custom_models.list_models()
               if not (m.get("base_url") and m.get("model"))]
    if bad_cfg:
        items.append(_item("ext-cfg", "外接模型配置", "fail",
                           f"{len(bad_cfg)} 个模型缺 Base URL 或模型名",
                           "打开「外接模型」逐个补全，否则调用会直接失败"))

    locals_ = [m for m in custom_models.list_models() if m.get("tier") == "local"]
    if locals_:
        results = await asyncio.gather(*[_probe_local(m["base_url"]) for m in locals_])
        dead = [m["name"] for m, r in zip(locals_, results) if not r["ok"]]
        alive = [m["name"] for m, r in zip(locals_, results) if r["ok"]]
        if dead and not alive:
            items.append(_item("ext-local", "本地模型服务", "fail",
                               f"连不上：{'、'.join(dead)}",
                               "确认 Ollama / LM Studio 已启动，端口与 Base URL 一致"))
        elif dead:
            items.append(_item("ext-local", "本地模型服务", "warn",
                               f"可用 {len(alive)} 个，连不上 {len(dead)} 个")
                         )
        else:
            items.append(_item("ext-local", "本地模型服务", "ok",
                               f"{len(alive)} 个可连接（{results[0]['detail']}）"))

    # ── 5. 配置里的坑 ───────────────────────────────────────────
    try:
        from .db import get_setting
        ds = get_setting("deepseek") or {}
        for sk in (ds.get("skills") or []):
            p = Path(str(sk.get("path") or ""))
            if sk.get("enabled") and not p.is_file():
                items.append(_item("skill-file", "Skill 文件", "warn",
                                   f"{p.name} 不存在", "到「Skill」页重新选一次文件"))
                break
    except Exception:  # noqa: BLE001
        pass

    # 默认模型配了但现在不可用
    if default_models:
        avail = {f"custom:{m['id']}" for m in custom_models.list_models()}
        broken = [k for k, v in default_models.items()
                  if v and str(v).startswith("custom:") and str(v) not in avail]
        if broken:
            items.append(_item("default-models", "默认模型", "warn",
                               f"{len(broken)} 项指向已删除的模型（{'、'.join(broken)}）",
                               "到「默认模型」重新选一次"))

    # 前端构建
    dist = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "index.html"
    if not dist.is_file():
        items.append(_item("frontend", "前端产物", "fail",
                           "frontend/dist/index.html 不存在", "在 frontend 目录执行 npm run build"))

    order = {"fail": 0, "warn": 1, "ok": 2}
    items.sort(key=lambda x: order.get(x["status"], 3))
    summary = {
        "fail": sum(1 for i in items if i["status"] == "fail"),
        "warn": sum(1 for i in items if i["status"] == "warn"),
        "ok": sum(1 for i in items if i["status"] == "ok"),
    }
    return {"ok": summary["fail"] == 0, "summary": summary, "items": items}
