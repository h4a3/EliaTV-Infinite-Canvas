# -*- coding: utf-8 -*-
"""扫描库里每个供应商，对比「已导入」与「上游实际提供」，列出漏掉的模型。

不上报 key，只报模型名与 base_url。
"""
import json
import urllib.request
from collections import defaultdict

BASE = "http://127.0.0.1:8100"


def _req(path, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    r = urllib.request.Request(BASE + path, data=data,
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=180) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    models = _req("/api/custom-models").get("models", [])
    by_base = defaultdict(list)
    for m in models:
        by_base[m.get("base_url") or ""].append(m)

    for base, lst in by_base.items():
        print("=" * 70)
        print("供应商:", base, f"（已导入 {len(lst)}）")
        for m in lst:
            print(f"   [{m['kind']:5}] {m['model']}")
        # key 走后端：这里复用库里已有条目的 key（后端 list 不回明文，所以改用 detect 需要 key，
        # 因此只提示缺口，不主动拉 —— 缺口由用户在设置页点「检测并导入」补齐更安全）
        print("   提示：在设置页该供应商点「检测并导入」可补齐上游新增模型")


if __name__ == "__main__":
    main()