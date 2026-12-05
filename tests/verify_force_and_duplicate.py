# -*- coding: utf-8 -*-
"""回归：①「重新生成同一提示词」不能被内容级去重静默吞掉
        ② 任务在跑时发送按钮必须禁用（防重复提交 → 双扣额度）

⚠️⚠️ **这个测试以前真的会给豆包发生成请求**（2026-10-24 事故）：
   它直接 POST `/api/generate/video` 来验证「不带 force 会被去重 / 带 force 会新建」，
   结果**真的建了豆包任务**（提示词「同样的提示词」）：
   一条卡在「等你确认」、一条卡在「等账号」，**占着 acc02 的槽位**，
   用户在自己的画布上反而生成不了
   （用户 2026-10-24：「我都没有生成，后端怎么有两个任务卡着」）。
   ✅ 现在改成**函数级**验证判据（`content_dedupe_enabled` + `_find_recent_duplicate`），
      不碰上游、不扣额度、不占账号。

① 判据：`force=true` → 不做内容去重；不带 force → 才做。
② 内容指纹：同节点+同提示词+同参数 能被 `_find_recent_duplicate` 命中。
③ 浏览器：任务在跑时发送按钮必须禁用（点了也不能产生第二个任务）。
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import httpx  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from backend import db  # noqa: E402
from backend.db import execute, now  # noqa: E402
from backend.routers import generate as G  # noqa: E402

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)
ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


db.init()

# ══ ① 去重闸门判据（纯函数，不调上游）══════════════════════════════════════
print("① content_dedupe_enabled（为什么必须带 force）")
base = dict(canvas_id="x", source_node_id="n1", prompt="同样的提示词",
            duration=5, ratio="16:9", model="seedance_v2.0", provider="doubao")
check("doubao + 不带 force → 去重生效（脚本连发被挡）",
      G.content_dedupe_enabled(G.GenerateIn(**base)) is True)
check("doubao + force=True → **不去重**（用户手动点生成）",
      G.content_dedupe_enabled(G.GenerateIn(**base, force=True)) is False)
check("custom 渠道 → 不走这条内容去重",
      G.content_dedupe_enabled(G.GenerateIn(**{**base, "provider": "custom"})) is False)

# ══ ② 内容指纹能被命中（也不调上游）════════════════════════════════════════
print("\n② _find_recent_duplicate 能认出「同款任务」")
cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_force", "ratio": "16:9"}).json()
cid = cv["id"]
NID = "vnode"
OLD = "force_old_task"
execute(
    "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
    "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
    (OLD, cid, NID, "doubao", "done",
     '{"prompt":"同样的提示词","duration":5,"ratio":"16:9","model":"seedance_v2.0",'
     '"clarity":"","audio":false,"count":1,"ref_file_ids":[]}',
     '{"file_id":"x"}', now(), now()))
try:
    probe = G.GenerateIn(canvas_id=cid, source_node_id=NID, provider="doubao",
                         prompt="同样的提示词", duration=5, ratio="16:9",
                         model="seedance_v2.0", clarity="", audio=False, count=1,
                         ref_file_ids=[])
    dup = G._find_recent_duplicate(probe, "同样的提示词")
    check("同节点+同提示词+同参数 → 命中旧任务",
          bool(dup) and dup.get("id") == OLD, str((dup or {}).get("id")))
    dup2 = G._find_recent_duplicate(probe, "换了一句提示词")
    check("提示词不同 → 不命中", not dup2, str((dup2 or {}).get("id")))
finally:
    execute("DELETE FROM tasks WHERE id=?", (OLD,))

# ══ ③ 浏览器：任务在跑时按钮必须禁用 ══════════════════════════════════════
print("\n③ 任务在跑时，发送按钮必须禁用（点了不该产生第二个任务）")
import json as _json  # noqa: E402

NID2 = "vrun"
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [{"id": NID2, "type": "video", "position": {"x": -170, "y": -130},
               "data": {"title": "视频节点", "content": "让画面动起来", "fileId": None,
                        "meta": {}, "width": 420, "height": 260}}],
    "edges": [], "viewport": {"x": 620, "y": 400, "zoom": 1}}).raise_for_status()

try:
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1200, "height": 820})
        # 拦截任务轮询：让前端看到「正在跑」，不依赖后台 poller
        row = {"id": "run_task", "canvas_id": cid, "source_node_id": NID2,
               "provider": "doubao", "status": "running", "provider_task_id": None,
               "file_id": None, "error": None, "created_at": now(), "updated_at": now(),
               "result": {"progress": "豆包生成中…已等待 10 秒"}}

        def tasks_handler(route):
            body = {"tasks": [row]} if "canvas_id" in route.request.url else row
            route.fulfill(status=200, content_type="application/json",
                          body=_json.dumps(body))

        pg.route("**/api/tasks**", tasks_handler)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000)
        time.sleep(3.5)
        pg.click('.react-flow__node .canvas-node')
        time.sleep(0.8)

        state = pg.evaluate("""()=>{
            const btn=document.querySelector('button.composer-send[title^="开始生成"]');
            if(!btn) return 'no-button';
            return btn.disabled ? 'disabled' : 'enabled';
        }""")
        check("按钮被禁用（或不存在）", state in ("disabled", "no-button"), f"状态={state}")
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
