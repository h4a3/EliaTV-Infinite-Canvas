# -*- coding: utf-8 -*-
"""按用户要求：DeepSeek 官方支持的全部模型都导入进去。

key 从本机后端 settings 里取，不落盘、不打印。
"""
import json
import urllib.request

BASE = "http://127.0.0.1:8100"


def _req(path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    r = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(r, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    st = _req("/api/settings")
    ds = (st.get("deepseek") or {})
    key = (ds.get("api_key") or "").strip()
    api_base = (ds.get("api_base") or "https://api.deepseek.com").rstrip("/")
    if not key:
        print("没有 DeepSeek API Key，跳过")
        return
    if not api_base.endswith("/v1"):
        api_base += "/v1"

    print("检测地址:", api_base, " key:", key[:4] + "*" * 6 + key[-3:])
    res = _req("/api/custom-models/detect",
               {"base_url": api_base, "api_key": key, "import_all": True})
    if not res.get("ok"):
        print("检测失败:", res.get("error"))
        return
    print("上游返回模型数:", res.get("found"))
    for m in res.get("models", []):
        print(f"   [{m.get('kind'):5}] {m.get('id')}")
    imp = res.get("imported") or {}
    print("新增:", imp.get("added"), "跳过已存在:", imp.get("skipped"))

    # 回读校验
    now = _req("/api/custom-models").get("models", [])
    ds_models = [m for m in now
                 if (m.get("base_url") or "").rstrip("/").endswith("deepseek.com")]
    print("--- 读回复核：库里 DeepSeek 侧模型 ---")
    for m in ds_models:
        print(f"   [{m.get('kind'):5}] {m.get('model')}  (id={m.get('id')})")
    print("合计:", len(ds_models))


if __name__ == "__main__":
    main()