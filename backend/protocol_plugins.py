# -*- coding: utf-8 -*-
"""协议插件：manifest 加载与执行。

一个 manifest 描述「怎么把统一请求翻译成某个供应商的 HTTP 请求」，
以及「怎么把它的响应翻译回统一结果」。加了新供应商 = 加一个 JSON 文件，
**不用改 Python 代码**。

目录约定（与 BeefTV 的 plugin-packages 同构）：
    plugins/<id>/manifest.json

manifest 结构（BeefTV plugin/v2 的子集，够用且好维护）：

    {
      "id": "agnes-image",
      "name": "Agnes Image",
      "capabilities": ["image"],
      "baseUrl": "https://apihub.agnes-ai.com/v1",
      "auth": {"type": "bearer", "field": "apiKey"},
      "parameters": [
        {"name": "model", "type": "string", "required": true, "mapping": "model"},
        {"name": "prompt", "type": "string", "required": true, "mapping": "prompt"},
        {"name": "images", "type": "media[]", "required": false},
        {"name": "aspectRatio", "type": "string", "required": false},
        {"name": "providerOptions", "type": "object", "required": false}
      ],
      "validations": [{"assert": {...表达式...}, "message": "提示文案"}],
      "create": {
        "method": "POST",
        "path": "/images/generations",
        "contentType": "application/json",
        "body": { ...表达式树... },
        "originPath": false
      },
      "response": {
        "status": "succeeded",
        "images": { ...表达式树... },
        "text":   { ...表达式树... },      // 可选，对话类
        "errorPaths": ["error.code", "code"],
        "messagePaths": ["error.message", "message", "msg"]
      }
    }

统一请求（env）：
    {
      "config":   {"apiKey": "...", "baseUrl": "...", "useEnvProxy": false},
      "request":  {"model","prompt","aspectRatio","resolution","quality",
                   "images":[{"url","dataUrl","order","role"}],
                   "providerOptions": {...}},
      "response": <上游原始响应>
    }
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .protocol_expr import evaluate, path_value

PLUGINS_DIR = Path(__file__).resolve().parent.parent / "plugins"


class PluginError(Exception):
    """manifest 自身有问题（找不到、JSON 坏了、算子不支持）"""


class ProtocolError(Exception):
    """按manifest 发出去的请求失败了（网络/上游报错）"""


# ── 加载 ──────────────────────────────────────────────────────────

_cache: Optional[Dict[str, dict]] = None


def _load_all() -> Dict[str, dict]:
    """扫描 plugins/ 下所有 manifest，按 id 索引（进程内缓存）。"""
    global _cache
    if _cache is not None:
        return _cache
    out: Dict[str, dict] = {}
    if PLUGINS_DIR.is_dir():
        for mf in sorted(PLUGINS_DIR.glob("*/manifest.json")):
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                raise PluginError(f"{mf.name} 不是合法 JSON：{exc}") from exc
            pid = data.get("id") or mf.parent.name
            data["_dir"] = str(mf.parent)
            out[pid] = data
    _cache = out
    return out


def reload() -> None:
    """清缓存（新增/修改插件后调用，或提供 HTTP 端点手动触发）。"""
    global _cache
    _cache = None


def list_plugins() -> List[Dict[str, Any]]:
    """插件清单（给设置页展示）：去掉内部字段。"""
    out = []
    for pid, m in _load_all().items():
        out.append({
            "id": pid, "name": m.get("name") or pid,
            "capabilities": m.get("capabilities") or [],
            "baseUrl": m.get("baseUrl") or "",
            "description": m.get("description") or "",
            "parameterCount": len(m.get("parameters") or []),
            "hasValidations": bool(m.get("validations")),
        })
    return out


def get(pid: str) -> dict:
    """按 id 取manifest。"""
    all_ = _load_all()
    m = all_.get(pid)
    if not m:
        raise PluginError(f"协议插件不存在：{pid}")
    return m


# ── 校验 ──────────────────────────────────────────────────────────


def validate_request(manifest: dict, request: Dict[str, Any]) -> None:
    """跑 manifest.validations，任一不通过就抛错（文案取自 message）。"""
    for rule in manifest.get("validations") or []:
        assert_expr = rule.get("assert")
        if assert_expr is None:
            continue
        if not _truth(evaluate(assert_expr, {"request": request})):
            raise ProtocolError(rule.get("message") or "请求参数不合法")


def _truth(v: Any) -> bool:
    from .protocol_expr import _truthy
    return _truthy(v)


# ── 构造请求 ──────────────────────────────────────────────────────


def build_request(manifest: dict, config: Dict[str, Any],
                  request: Dict[str, Any]) -> Dict[str, Any]:
    """把统一请求翻译成 {method, url, headers, json|form|files}。"""
    validate_request(manifest, request)
    create = manifest.get("create") or {}
    env = {"config": config or {}, "request": request or {}}

    base = (config.get("baseUrl") or manifest.get("baseUrl") or "").rstrip("/")
    if create.get("originPath"):
        # 插件包自带 path 模板时，以 manifest.baseUrl 为准再拼 path
        path = create.get("path") or ""
    else:
        path = create.get("path") or ""
        if not path.startswith("/"):
            path = "/" + path
    url = base + path

    headers: Dict[str, str] = {}
    for k, v in (create.get("headers") or {}).items():
        headers[k] = str(evaluate(v, env) or "")

    auth = manifest.get("auth") or {}
    if auth.get("type") == "bearer":
        key = (config.get(auth.get("field") or "apiKey") or "").strip()
        if key:
            headers.setdefault("Authorization", f"Bearer {key}")
    elif auth.get("type") == "header":
        key = (config.get(auth.get("field") or "apiKey") or "").strip()
        if key:
            headers.setdefault(auth.get("header") or "X-Api-Key", key)

    out: Dict[str, Any] = {
        "method": create.get("method") or "POST",
        "url": url,
        "headers": headers,
    }
    if create.get("query"):
        q = evaluate(create["query"], env)
        if isinstance(q, dict) and q:
            out["params"] = q
    if create.get("files") is not None:
        f = evaluate(create["files"], env)
        if isinstance(f, list) and f:
            out["files"] = f
    if create.get("body") is not None:
        b = evaluate(create["body"], env)
        if create.get("contentType") == "application/x-www-form-urlencoded":
            out["form"] = b
        else:
            out["json"] = b
    return out


# ── 解析响应 ──────────────────────────────────────────────────────


def parse_response(manifest: dict, payload: Any) -> Dict[str, Any]:
    """把上游响应翻译成统一结果：{images:[url|dataUrl], text, ...}。

    失败语义保持：errorPaths / messagePaths 命中就抛 ProtocolError，
    **不包装成成功** —— 否则用户会看到「生成成功」但拿到空图。
    """
    resp_spec = manifest.get("response") or {}
    env = {"response": payload}

    # ── 二进制响应（TTS / 下载类端点）──────────────────────────────────
    # 上游直接返回音频字节而不是 JSON（如 OpenAI 的 POST /v1/audio/speech）。
    # 对齐 BeefTV openai-audio 的 "binaryPayload": true + "resultKind": "audio"。
    if resp_spec.get("binaryPayload") and isinstance(payload, (bytes, bytearray)):
        data = bytes(payload)
        if not data:
            raise ProtocolError("上游返回了空的二进制内容")
        # 上游出错时有时仍返回 200 + JSON 错误体，magic 不匹配就该按错误处理
        if data[:1] == b"{":
            try:
                err = json.loads(data.decode("utf-8", "replace"))
                msg = ""
                for mp in resp_spec.get("messagePaths") or ["error.message", "message"]:
                    msg = path_value(err, mp)
                    if msg:
                        break
                raise ProtocolError(_as_text(msg) or f"上游返回错误：{json.dumps(err, ensure_ascii=False)[:200]}")
            except ProtocolError:
                raise
            except Exception:  # noqa: BLE001
                pass
        return {
            "binary": data,
            "resultKind": resp_spec.get("resultKind") or "binary",
            "mimeType": resp_spec.get("mimeType") or "application/octet-stream",
            "status": resp_spec.get("status") or "succeeded",
        }

    for p in resp_spec.get("errorPaths") or []:
        code = path_value(payload, p)
        if code not in (None, "", 0, "0"):
            msg = ""
            for mp in resp_spec.get("messagePaths") or []:
                msg = path_value(payload, mp)
                if msg:
                    break
            raise ProtocolError(_as_text(msg) or f"上游返回错误码 {code}")

    out: Dict[str, Any] = {}
    imgs = evaluate(resp_spec.get("images"), env)
    if isinstance(imgs, list):
        out["images"] = [i for i in imgs if isinstance(i, dict)]
    txt = evaluate(resp_spec.get("text"), env)
    if txt is not None and not isinstance(txt, (dict, list)):
        out["text"] = _as_text(txt)
    status = resp_spec.get("status")
    if status:
        out["status"] = evaluate(status, env)
    return out


def _as_text(v: Any) -> str:
    if isinstance(v, str):
        return v
    from .protocol_expr import _as_str
    return _as_str(v)