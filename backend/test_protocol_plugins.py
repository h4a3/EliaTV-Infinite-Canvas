# -*- coding: utf-8 -*-
"""协议插件求值器与 manifest 的自测。

直接跑：  .venv/Scripts/python.exe -m backend.test_protocol_plugins
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import protocol_plugins as pp           # noqa: E402
from backend.protocol_expr import evaluate            # noqa: E402

PASS, FAIL = 0, 0


def check(name: str, got, want):
    global PASS, FAIL
    ok = got == want
    if ok:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name}\n      期望: {want!r}\n      实际: {got!r}")


def env(**kw):
    return {"request": kw}


def test_expr():
    print("\n[1] 表达式算子")
    check("$ref 取值", evaluate({"$ref": "request.model"}, env(model="m1")), "m1")
    check("$ref 缺失返回 None", evaluate({"$ref": "request.nope"}, env()), None)
    check("字符串 ${} 插值", evaluate("${request.model}-x", env(model="a")), "a-x")
    check("$coalesce 取首个非空", evaluate({"$coalesce": [{"$ref": "request.a"}, {"$ref": "request.b"}]},
                                   env(a="", b="B")), "B")
    check("$omitEmpty 空则 None", evaluate({"$omitEmpty": {"$ref": "request.a"}}, env(a="")), None)
    check("$omitEmpty 非空保留", evaluate({"$omitEmpty": {"$ref": "request.a"}}, env(a="v")), "v")
    check("$concat 拼接", evaluate({"$concat": ["a", {"$ref": "request.b"}, "c"]}, env(b="B")), "aBc")
    check("$trim+$lower", evaluate({"$lower": {"$trim": {"$ref": "request.a"}}}, env(a="  HiK ")), "hik")
    check("$split", evaluate({"$split": [{"$ref": "request.a"}, "x"]}, env(a="1x2")), ["1", "2"])
    check("$len 字符串按字符", evaluate({"$len": {"$ref": "request.a"}}, env(a="你好")), 2)
    check("$in 命中", evaluate({"$in": [{"$ref": "request.a"}, ["x", "y"]]}, env(a="y")), True)
    check("$eq 数值", evaluate({"$eq": [{"$len": {"$split": [{"$ref": "request.a"}, "x"]}}, 2]}, env(a="1024x1024")), True)
    check("$if then", evaluate({"$if": {"condition": {"$ref": "request.ok"}, "then": "Y", "else": "N"}},
                          env(ok=True)), "Y")
    check("$if else", evaluate({"$if": {"condition": {"$ref": "request.ok"}, "then": "Y", "else": "N"}},
                           env(ok=False)), "N")
    check("$switch 命中", evaluate({"$switch": {"cases": [
        {"when": {"$in": [{"$lower": {"$ref": "request.q"}}, ["2k", "hd"]]}, "then": "2K"}],
        "default": "1K"}}, env(q="HD")), "2K")
    check("$switch default", evaluate({"$switch": {"cases": [
        {"when": {"$in": [{"$lower": {"$ref": "request.q"}}, ["2k"]]}, "then": "2K"}],
        "default": "1K"}}, env(q="zz")), "1K")
    check("$map 遍历", evaluate({"$map": {"from": {"$ref": "request.list"}, "as": "i",
                                  "in": {"$ref": "i.v"}}},
                          env(list=[{"v": 1}, {"v": 2}])), [1, 2])
    check("$map 丢弃 None", evaluate({"$map": {"from": {"$ref": "request.list"}, "as": "i",
                                       "in": {"$ref": "i.maybe"}}},
                              env(list=[{"maybe": None}, {"maybe": "x"}])), ["x"])
    check("$filter", evaluate({"$filter": {"from": {"$ref": "request.list"}, "as": "i",
                                    "where": {"$gt": [{"$ref": "i.n"}, 1]}}},
                          env(list=[{"n": 1}, {"n": 5}])), [{"n": 5}])
    check("$sortByOrder（保留完整项，按 order 升序）",
          evaluate({"$sortByOrder": {"$ref": "request.list"}},
                   env(list=[{"order": 2, "t": "b"}, {"order": 1, "t": "a"}])),
          [{"order": 1, "t": "a"}, {"order": 2, "t": "b"}])
    check("$indexObject", evaluate({"$indexObject": {"from": {"$ref": "request.list"}, "as": "i",
                                            "prefix": "p", "value": {"$ref": "i.v"}}},
                              env(list=[{"v": "A"}, {"v": "B"}])), {"p0": "A", "p1": "B"})
    check("$merge", evaluate({"$merge": [{"a": 1}, {"b": 2}]}, {}), {"a": 1, "b": 2})
    check("$first/$last", evaluate({"$last": {"$ref": "request.list"}}, env(list=[1, 2, 3])), 3)
    check("$at", evaluate({"$at": [{"$ref": "request.list"}, 1]}, env(list=["a", "b"])), "b")
    check("$add", evaluate({"$add": [1, 2, 3]}, {}), 6)
    check("$divide", evaluate({"$divide": [10, 4]}, {}), 2.5)
    check("$ceilStep", evaluate({"$ceilStep": [{"$ref": "request.a"}, 4]}, env(a=9)), 12)
    check("$not", evaluate({"$not": {"$ref": "request.a"}}, env(a=0)), True)
    check("$and/$or", evaluate({"$and": [True, {"$ref": "request.a"}]}, env(a=True)), True)
    check("$or", evaluate({"$or": [False, {"$ref": "request.a"}]}, env(a=True)), True)
    check("$toBool", evaluate({"$toBool": {"$ref": "request.a"}}, env(a="x")), True)
    check("嵌套：$omitEmpty 丢掉 None 字段",
          evaluate({"k": {"$ref": "request.a"}, "j": None}, env(a="v")), {"k": "v"})
    try:
        evaluate({"$nope": 1}, {})
        check("未知算子应报错", "no-error", "error")
    except ValueError:
        check("未知算子应报错", "error", "error")


def test_manifest():
    print("\n[2] agnes-image manifest")
    m = pp.get("agnes-image")
    check("加载成功", bool(m), True)
    check("capabilities", m.get("capabilities"), ["image"])

    req = pp.build_request(m, {"apiKey": "K"}, {
        "model": "agnes-image-2.5-flash", "prompt": "一只猫",
        "aspectRatio": "16:9", "resolution": "2K",
        "images": [{"url": "https://x/a.png", "order": 2},
                   {"dataUrl": "data:image/png;base64,AAA", "order": 1}],
    })
    check("URL 拼接", req["url"], "https://apihub.agnes-ai.com/v1/images/generations")
    check("Bearer 鉴权", req["headers"].get("Authorization"), "Bearer K")
    body = req["json"]
    check("body.model", body.get("model"), "agnes-image-2.5-flash")
    check("size 由 resolution 推导", body.get("size"), "2K")
    check("ratio 透传", body.get("ratio"), "16:9")
    check("参考图按 order 排序 + coalesce",
          body["extra_body"]["image"],
          ["data:image/png;base64,AAA", "https://x/a.png"])
    check("response_format 默认 url", body["extra_body"].get("response_format"), "url")

    # ratio 非法应被 validations 拦下
    try:
        pp.build_request(m, {"apiKey": "K"},
                         {"model": "x", "prompt": "p", "aspectRatio": "abc"})
        check("非法比例应被拦截", "no-error", "error")
    except pp.ProtocolError as e:
        check("非法比例应被拦截", "比例" in str(e), True)

    # 无参考图时不应出现 image 键
    req2 = pp.build_request(m, {"apiKey": "K"},
                            {"model": "x", "prompt": "p", "aspectRatio": "1:1"})
    check("无参考图时不带 image", "image" in req2["json"].get("extra_body", {}), False)

    # 响应解析
    out = pp.parse_response(m, {"data": [{"url": "https://img/1.png"},
                                        {"b64_json": "QUJD"}]})
    check("解析 url", out["images"][0].get("url"), "https://img/1.png")
    check("解析 b64→dataUrl", out["images"][1].get("dataUrl"), "data:image/png;base64,QUJD")

    # 上游报错应抛错而不是包装成成功
    try:
        pp.parse_response(m, {"error": {"code": "insufficient_balance",
                                        "message": "insufficient balance"}})
        check("上游报错应抛错", "no-error", "error")
    except pp.ProtocolError as e:
        check("上游报错应抛错", "insufficient balance" in str(e), True)


def main():
    print("=" * 60)
    print("协议插件自测")
    print("=" * 60)
    test_expr()
    test_manifest()
    print("\n" + "=" * 60)
    print(f"通过 {PASS} · 失败 {FAIL}")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())