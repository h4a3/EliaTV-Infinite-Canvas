# -*- coding: utf-8 -*-
"""协议插件：声明式 manifest + 表达式求值器。

移植自 BeefTV `backend/internal/protocol/expression.go`（MIT，665 行 Go → 本文件）。

**为什么做这个**：加一个新的生图/视频供应商，以前要在 Python 里写一段适配代码；
做成声明式之后，新增供应商 = 写一个 JSON manifest，**不改代码**。

manifest 的 body / query / headers / response 字段可以是一棵 JSON 表达式树：

    {
      "body": {
        "model":  {"$ref": "request.model"},
        "size":   {"$omitEmpty": {"$if": {
                    "condition": {"$in": [{"$trim": {"$ref": "request.aspectRatio"}},
                                         ["1:1", "16:9", "9:16"]]},
                    "then": {"$trim": {"$ref": "request.aspectRatio"}},
                    "else": "1024x1024"}}},
        "image":  {"$omitEmpty": {"$map": {"from": {"$ref": "request.images"},
                                          "as": "media",
                                          "in":  {"$coalesce": [
                                                    {"$ref": "media.dataUrl"},
                                                    {"$ref": "media.url"}]}}}}
      }
    }

规则（与对方一致）：
  · 标量（数字/字符串/布尔/null）原样返回
  · 字符串里的 `${path}` 做路径插值
  · 数组：逐项求值，**丢掉 None**
  · 对象：**只有一个键且以 $ 开头 → 算子调用**；否则逐键求值，丢掉 None 的键
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Dict, List, Optional

# ── 基础类型判定（对应 Go 的 manifestString / manifestEmpty / manifestTruthy…）──


def _as_str(v: Any) -> str:
    """转字符串：字符串原样，其余按 JSON 编码（Go 里是 json.Marshal）。"""
    if isinstance(v, str):
        return v
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        # Go 的 json.Marshal(1.0) 会输出 1，这里保持整数形态
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)
    return json.dumps(v, ensure_ascii=False)


def _as_float(v: Any) -> float:
    try:
        if isinstance(v, bool):
            return 1.0 if v else 0.0
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, str):
            return float(v.strip() or 0)
    except (TypeError, ValueError):
        pass
    return 0.0


def _as_int(v: Any) -> int:
    try:
        if isinstance(v, bool):
            return 1 if v else 0
        if isinstance(v, (int, float)):
            return int(v)
        if isinstance(v, str):
            return int(float(v.strip() or 0))
    except (TypeError, ValueError):
        pass
    return 0


def _as_list(v: Any) -> List[Any]:
    return v if isinstance(v, list) else []


def _as_dict(v: Any) -> Dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _empty(v: Any) -> bool:
    """「空」判定：None / 空串 / 空数组 / 空对象（0 和 False 不算空）。"""
    if v is None:
        return True
    if isinstance(v, str):
        return v == ""
    if isinstance(v, (list, dict)):
        return len(v) == 0
    return False


def _truthy(v: Any) -> bool:
    """真值判定：数字非 0、字符串非空、数组/对象非空、None/False 为假。"""
    if v is None or v is False:
        return False
    if v is True:
        return True
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, (str, list, dict)):
        return len(v) > 0
    return bool(v)


def _norm_num(v: float) -> Any:
    """整数值的 float 归一为 int（对齐 Go 的 normalizeManifestNumber）。"""
    if isinstance(v, float) and math.isfinite(v) and v.is_integer():
        return int(v)
    return v


def _json_eq(a: Any, b: Any) -> bool:
    """按 JSON 编码比较（Go 里就是 marshal 后比字符串，能区分 1 与 "1"）。"""
    return json.dumps(a, ensure_ascii=False, sort_keys=True) == \
           json.dumps(b, ensure_ascii=False, sort_keys=True)


def path_value(root: Any, path: str) -> Any:
    """按点路径取值：`request.images` → root['request']['images']。

    数组会整段返回（manifest 里用 `item.url` 之类的路径在 $map 内部处理）。
    """
    if not path:
        return None
    cur = root
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list):
            # 支持 `data.0.url` 这种带下标的写法
            if part.isdigit():
                idx = int(part)
                cur = cur[idx] if 0 <= idx < len(cur) else None
            else:
                cur = None
        else:
            return None
        if cur is None:
            return None
    return cur


# ── 主求值 ──────────────────────────────────────────────────────────


def evaluate(template: Any, env: Dict[str, Any]) -> Any:
    """对 manifest 里的一个模板片段求值。"""
    if template is None or isinstance(template, (bool, int, float)):
        return template
    if isinstance(template, str):
        s = template.strip()
        # 整串就是一个 ${path} → 返回该路径的值（保留原类型）
        if s.startswith("${") and s.endswith("}"):
            return path_value(env, s[2:-1].strip())
        # 串里夹着 ${path} → 做文本插值
        if "${" in template:
            return interpolate_dollar(template, env)
        return template
    if isinstance(template, list):
        out: List[Any] = []
        for item in template:
            v = evaluate(item, env)
            if v is not None:
                out.append(v)
        return out
    if isinstance(template, dict):
        if len(template) == 1:
            op, operand = next(iter(template.items()))
            if isinstance(op, str) and op.startswith("$"):
                return _apply_op(op, operand, env)
        out_map: Dict[str, Any] = {}
        for k, item in template.items():
            v = evaluate(item, env)
            if v is not None:
                out_map[k] = v
        return out_map
    return template


def _apply_op(op: str, operand: Any, env: Dict[str, Any]) -> Any:
    """执行一个 $ 算子。"""
    # 取值类
    if op == "$ref":
        if not isinstance(operand, str):
            raise ValueError("$ref 需要字符串路径")
        return path_value(env, operand)
    if op == "$literal":
        return operand
    if op in ("$coalesce", "$default"):
        for item in _as_list(operand):
            v = evaluate(item, env)
            if not _empty(v):
                return v
        return None
    if op == "$concat":
        return "".join(_as_str(evaluate(i, env)) for i in _as_list(operand)
                       if evaluate(i, env) is not None)
    if op == "$concatArrays":
        out: List[Any] = []
        for item in _as_list(operand):
            out.extend(_as_list(evaluate(item, env)))
        return out

    # 集合操作
    if op in ("$map", "$filter"):
        spec = _as_dict(operand)
        items = _as_list(evaluate(spec.get("from"), env))
        alias = _as_str(spec.get("as")).strip() or "item"
        out_list: List[Any] = []
        for idx, item in enumerate(items):
            child = dict(env)
            child[alias] = item
            child[alias + "Index"] = idx
            if op == "$filter":
                if _truthy(evaluate(spec.get("where"), child)):
                    out_list.append(item)
            else:
                mapped = evaluate(spec.get("in"), child)
                if mapped is not None:
                    out_list.append(mapped)
        return out_list

    if op == "$indexObject":
        spec = _as_dict(operand)
        items = _as_list(evaluate(spec.get("from"), env))
        alias = _as_str(spec.get("as")).strip() or "item"
        prefix = _as_str(evaluate(spec.get("prefix"), env))
        limit = len(items)
        if spec.get("max") is not None:
            cap = _as_int(evaluate(spec.get("max"), env))
            if 0 <= cap < limit:
                limit = cap
        out_idx: Dict[str, Any] = {}
        for idx, item in enumerate(items[:limit]):
            child = dict(env)
            child[alias] = item
            child[alias + "Index"] = idx
            v = evaluate(spec.get("value"), child)
            if v is not None and not _empty(v):
                out_idx[f"{prefix}{idx}"] = v
        return out_idx

    if op in ("$first", "$last"):
        items = _as_list(evaluate(operand, env))
        if not items:
            return None
        return items[-1] if op == "$last" else items[0]

    if op == "$at":
        vals = _as_list(operand)
        if len(vals) != 2:
            raise ValueError("$at 需要 [数组, 下标]")
        items = _as_list(evaluate(vals[0], env))
        idx = _as_int(evaluate(vals[1], env))
        return items[idx] if 0 <= idx < len(items) else None

    if op == "$len":
        v = evaluate(operand, env)
        if isinstance(v, (list, dict)):
            return len(v)
        if isinstance(v, str):
            return len(v)          # Go 里是 len([]rune) = 字符数
        return 0

    if op == "$split":
        vals = _as_list(operand)
        if len(vals) != 2:
            raise ValueError("$split 需要 [值, 分隔符]")
        sep = _as_str(evaluate(vals[1], env))
        if not sep:
            raise ValueError("$split 分隔符不能为空")
        return _as_str(evaluate(vals[0], env)).split(sep)

    if op == "$sortByOrder":
        # 稳定排序：按每项的 order 字段升序
        items = list(_as_list(evaluate(operand, env)))
        return sorted(items, key=lambda it: _as_int(path_value(it, "order")))

    if op == "$merge":
        out_m: Dict[str, Any] = {}
        for item in _as_list(operand):
            out_m.update(_as_dict(evaluate(item, env)))
        return out_m

    # 条件
    if op == "$if":
        spec = _as_dict(operand)
        cond = evaluate(spec.get("condition"), env)
        if _truthy(cond):
            return evaluate(spec.get("then"), env)
        return evaluate(spec.get("else"), env)

    if op == "$switch":
        spec = _as_dict(operand)
        for raw_case in _as_list(spec.get("cases")):
            c = _as_dict(raw_case)
            if _truthy(evaluate(c.get("when"), env)):
                return evaluate(c.get("then"), env)
        return evaluate(spec.get("default"), env)

    if op == "$omitEmpty":
        v = evaluate(operand, env)
        return None if _empty(v) else v

    # 字符串 / 类型转换
    if op in ("$lower", "$upper", "$trim", "$toString", "$toInt", "$toFloat",
              "$toBool", "$json", "$dataMime", "$dataPayload"):
        v = evaluate(operand, env)
        if op == "$lower":
            return _as_str(v).lower()
        if op == "$upper":
            return _as_str(v).upper()
        if op == "$trim":
            return _as_str(v).strip()
        if op == "$toString":
            return _as_str(v)
        if op == "$toInt":
            return _as_int(v)
        if op == "$toFloat":
            try:
                return float(_as_str(v))
            except ValueError:
                return None
        if op == "$toBool":
            return _truthy(v)
        if op == "$json":
            return json.dumps(v, ensure_ascii=False)
        if op == "$dataMime":
            return _data_mime(_as_str(v))
        return _data_payload(_as_str(v))

    # 数学
    if op in ("$add", "$multiply", "$divide", "$min", "$max"):
        vals = _as_list(operand)
        if not vals:
            raise ValueError(f"{op} 需要数组")
        if op == "$divide":
            if len(vals) != 2:
                raise ValueError("$divide 需要 [被除数, 除数]")
            den = _as_float(evaluate(vals[1], env))
            if den == 0:
                raise ValueError("$divide 除数不能为 0")
            return _norm_num(_as_float(evaluate(vals[0], env)) / den)
        nums = [_as_float(evaluate(v, env)) for v in vals]
        if op == "$multiply":
            r = 1.0
            for x in nums:
                r *= x
        elif op == "$min":
            r = min(nums)
        elif op == "$max":
            r = max(nums)
        else:
            r = sum(nums)
        return _norm_num(r)

    if op == "$ceilStep":
        vals = _as_list(operand)
        if len(vals) != 2:
            raise ValueError("$ceilStep 需要 [值, 步长]")
        step = _as_float(evaluate(vals[1], env))
        if step <= 0:
            raise ValueError("$ceilStep 步长必须为正")
        return _norm_num(math.ceil(_as_float(evaluate(vals[0], env)) / step) * step)

    # 比较 / 逻辑
    if op in ("$eq", "$ne", "$gt", "$gte", "$lt", "$lte", "$in", "$and", "$or"):
        return _compare(op, operand, env)

    if op == "$not":
        return not _truthy(evaluate(operand, env))

    raise ValueError(f"不支持的算子 {op}")


def _compare(op: str, operand: Any, env: Dict[str, Any]) -> Any:
    vals = [evaluate(v, env) for v in _as_list(operand)]
    if op in ("$and", "$or"):
        if op == "$and":
            return all(_truthy(v) for v in vals)
        return any(_truthy(v) for v in vals)
    if len(vals) != 2:
        raise ValueError(f"{op} 需要两个操作数")
    left, right = vals
    if op == "$eq":
        return _json_eq(left, right)
    if op == "$ne":
        return not _json_eq(left, right)
    if op == "$gt":
        return _as_float(left) > _as_float(right)
    if op == "$gte":
        return _as_float(left) >= _as_float(right)
    if op == "$lt":
        return _as_float(left) < _as_float(right)
    if op == "$lte":
        return _as_float(left) <= _as_float(right)
    # $in：右操作数是数组
    return any(_json_eq(left, item) for item in _as_list(right))


_MIME_BY_EXT = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif", ".mp4": "video/mp4",
    ".webm": "video/webm", ".mp3": "audio/mpeg", ".wav": "audio/wav",
}


def _data_mime(data_url: str) -> str:
    m = re.match(r"^data:([^;,]+)", data_url or "")
    return m.group(1) if m else "application/octet-stream"


def _data_payload(data_url: str) -> str:
    return (data_url or "").split(",", 1)[1] if "," in (data_url or "") else ""


def interpolate(text: str, env: Dict[str, Any]) -> str:
    """字符串里的 `{{path}}` 插值（对应 Go 的 interpolateManifestString，双花括号）。"""
    out = text
    while True:
        start = out.find("{{")
        if start < 0:
            return out
        end_rel = out.find("}}", start + 2)
        if end_rel < 0:
            return out
        end = start + 2 + end_rel
        out = out[:start] + _as_str(path_value(env, out[start + 2:end].strip())) + out[end + 2:]


def interpolate_dollar(text: str, env: Dict[str, Any]) -> str:
    """字符串里夹着 `${path}` 的文本插值（单花括号，与 Go 的 `${}` 整串语义配套）。

    整串恰好是 `${path}` 时由evaluate 直接返回原类型的值；
    只有「夹在中间」的情况走这里做文本替换。
    """
    return re.sub(r"\$\{([^{}]+)\}",
                  lambda m: _as_str(path_value(env, m.group(1).strip())), text)