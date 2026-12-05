# -*- coding: utf-8 -*-
"""模型测速结果的存取。

放在后端而不是 localStorage 的原因：测速是**一次性开销**（真的发请求），
结果也应该跟着「外接模型」这条配置走 —— 用户删掉模型，测速记录一起清掉；
换台机器登录，列表里仍然能看到上次测的结果。

存 `data/model_speed.json`，结构：
```json
{"custom:abc": {"model": "...", "first_token_ms": 320, "tokens_per_sec": 42.1,
                "total_ms": 2100, "at": "2026-10-16T21:00:00"}}
```
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

_LOCK = threading.Lock()
_PATH = Path(__file__).resolve().parent.parent / "data" / "model_speed.json"


def _read_raw() -> Dict[str, Any]:
    try:
        if _PATH.exists():
            data = json.loads(_PATH.read_text("utf-8"))
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def read_all() -> Dict[str, Any]:
    with _LOCK:
        return _read_raw()


def record(model_key: str, result: Dict[str, Any]) -> None:
    """记一次测速。失败的也记（含 error），列表上能显示「上次失败」。"""
    if not model_key:
        return
    with _LOCK:
        data = _read_raw()
        row = dict(result or {})
        row["at"] = datetime.now().isoformat(timespec="seconds")
        data[model_key] = row
        try:
            _PATH.parent.mkdir(parents=True, exist_ok=True)
            # 先写临时文件再替换：避免写到一半进程被杀导致文件损坏
            tmp = _PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
            tmp.replace(_PATH)
        except Exception:
            pass


def forget(model_keys: list[str]) -> None:
    """删模型时顺手清掉它的测速记录。"""
    with _LOCK:
        data = _read_raw()
        changed = False
        for k in model_keys:
            if k in data:
                data.pop(k, None)
                changed = True
        if not changed:
            return
        try:
            tmp = _PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
            tmp.replace(_PATH)
        except Exception:
            pass
