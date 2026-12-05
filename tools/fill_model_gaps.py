# -*- coding: utf-8 -*-
"""对库里每个供应商调一次 /v1/models，列出并导入缺口模型。

直接在 Python 里复用后端模块，能拿到明文 key（不经过 HTTP 列表接口的打码）。
"""
import asyncio
import sys
from collections import defaultdict

sys.path.insert(0, r"E:\EliaTV-Infinite-Canvas")

from backend import custom_models as cm  # noqa: E402


async def main():
    models = cm.list_models()
    by_base = defaultdict(list)
    for m in models:
        by_base[(m.get("base_url") or "")].append(m)

    total_added = 0
    for base, lst in by_base.items():
        print("=" * 72)
        print(f"供应商: {base}   已导入 {len(lst)} 个")
        for m in lst:
            print(f"   [{m.get('kind'):5}] {m.get('model')}")

        cfg = dict(lst[0])
        cfg["base_url"] = base
        res = await cm.fetch_remote_models(cfg)
        if not res["ok"]:
            print(f"   ⚠ 上游检测失败: {res['error']}")
            continue
        upstream = {m["id"] for m in res["models"]}
        have = {m.get("model") for m in lst}
        missing = sorted(upstream - have)
        print(f"   上游提供 {len(upstream)} 个，缺口 {len(missing)}: {missing or '无'}")
        if missing:
            wanted = [m for m in res["models"] if m["id"] in set(missing)]
            out = cm.import_models(cfg, wanted)
            total_added += out["added"]
            print(f"   → 新增 {out['added']}，跳过 {out['skipped']}")

    print("=" * 72)
    print("合计新增:", total_added)

    print("\n--- 读回复核：最终库状态 ---")
    from collections import Counter
    final = cm.list_models()
    print("总计:", len(final), dict(Counter(m.get("kind") for m in final)))
    for base, lst in sorted({b: [m for m in final if m.get("base_url") == b]
                             for b in {m.get("base_url") for m in final}}.items()):
        print(f"  · {base}")
        for m in lst:
            print(f"      [{m.get('kind'):5}] {m.get('name'):24} ({m.get('model')})")


if __name__ == "__main__":
    asyncio.run(main())