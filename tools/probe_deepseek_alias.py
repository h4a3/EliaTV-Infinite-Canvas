# -*- coding: utf-8 -*-
"""探测 DeepSeek 官方文档里挂着、但 /v1/models 未列出的对外模型名。

deepseek-chat / deepseek-reasoning 这类对外名在 /v1/models 里常被内部名替代，
但文档仍作为正式入口；这里逐个真发一次最小请求确认可用性，再决定是否导入。
"""
import json
import urllib.request

BASE = "http://127.0.0.1:8100"
CANDS = ["deepseek-chat", "deepseek-reasoner", "deepseek-reasoning",
         "deepseek-coder", "deepseek-flash", "deepseek-v4-pro"]


def _req(path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    r = urllib.request.Request(BASE + path, data=data,
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    st = _req("/api/settings")
    ds = (st.get("deepseek") or {})
    key = (ds.get("api_key") or "").strip()
    api_base = (ds.get("api_base") or "https://api.deepseek.com").rstrip("/")
    if not api_base.endswith("/v1"):
        api_base += "/v1"

    ok = []
    for name in CANDS:
        try:
            r = urllib.request.Request(
                api_base + "/chat/completions",
                data=json.dumps({"model": name,
                                 "messages": [{"role": "user", "content": "hi"}],
                                 "max_tokens": 1}).encode(),
                headers={"Content-Type": "application/json",
                         "Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(r, timeout=60) as resp:
                json.loads(resp.read().decode("utf-8"))
            print(f"  ✅ {name}")
            ok.append(name)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:120]
            print(f"  ❌ {name}  HTTP {e.code}  {body}")
        except Exception as e:
            print(f"  ❌ {name}  {type(e).__name__}: {str(e)[:100]}")

    print("\n可用的对外模型名:", ok)
    # 把可用但库里没有的补进去
    have = {m.get("model") for m in _req("/api/custom-models").get("models", [])
            if (m.get("base_url") or "").rstrip("/").endswith("deepseek.com")}
    added = []
    for name in ok:
        if name in have:
            continue
        _req("/api/custom-models", {
            "name": name.replace("deepseek-", "DeepSeek ").replace("-", " ").title(),
            "kind": "chat", "base_url": api_base, "api_key": key,
            "model": name, "note": "DeepSeek 官方",
        })
        added.append(name)
    print("补充导入:", added or "无（均已存在）")

    print("--- 读回复核 ---")
    for m in _req("/api/custom-models").get("models", []):
        if (m.get("base_url") or "").rstrip("/").endswith("deepseek.com"):
            print(f"   [{m.get('kind')}] {m.get('name'):22} ({m.get('model')})")


if __name__ == "__main__":
    main()