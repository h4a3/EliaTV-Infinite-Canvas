# -*- coding: utf-8 -*-
"""回归：重新打开画布后，已生成好的视频必须能自动回填到节点（用户 2026-10-24）。

### 原始故障（用户数据）
节点 `nmvkd1udtbdq` 的 `file_id` 是 NULL，但它的任务 `34ff69bf51bc` 是 **done**、
`file_id = a3907ddd4360`、文件也在磁盘上 → 退出画布再进来就是空节点。

### 根因
节点轮询把该节点**所有历史任务**混在一起：
`bad = find(failed||cancelled)` 命中**任意一条旧的 failed** 就 `return`
→ 「回填 done」的分支永远走不到（视频「丢了」），
   同时正在跑的**新**任务被旧 failed 误判成已结束（生成中卡片一进画布就没）。

### 修法
只看**第一条（最新）任务**，按它的状态分支。

⚠️ 本测试用**临时画布 + 真实视频文件**，不再依赖用户正在编辑的那张画布
   （否则节点位置会变、并发保存还会撞 409 → 误报）。
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import httpx  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from backend import db  # noqa: E402
from backend.db import execute, now, query_one  # noqa: E402

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=30)
ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


db.init()

# 找一个**真实存在**的视频文件来冒充「已生成好的视频」
vi = query_one(
    "SELECT id, path FROM files WHERE mime LIKE 'video/%' AND (deleted_at IS NULL) "
    "ORDER BY created_at DESC LIMIT 1")
if not vi or not os.path.exists(vi["path"]):
    print("没有可用的视频文件（先随便生成一条），跳过")
    sys.exit(0)
FID = vi["id"]
print(f"用文件 {FID}（{vi['path']}）")

cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_restore", "ratio": "16:9"}).json()
cid = cv["id"]
NID = "rv"
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [{"id": NID, "type": "video", "position": {"x": -170, "y": -130},
               "data": {"title": "视频节点", "content": "让画面动起来", "fileId": None,
                        "meta": {}, "width": 420, "height": 260}}],
    "edges": [], "viewport": {"x": 620, "y": 400, "zoom": 1}}).raise_for_status()

# 该节点：一条**旧的 failed** + 一条**最新的 done（带文件）**
# ⚠️ 这正是踩坑的组合：旧 failed 会把回填分支拦掉
execute(
    "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
    "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
    ("rv_old", cid, NID, "doubao", "failed", '{"prompt":"x"}',
     '{}', "2026-10-24T20:00:00", "2026-10-24T20:00:10"))
execute(
    "INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
    "created_at,updated_at,file_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
    ("rv_new", cid, NID, "doubao", "done", '{"prompt":"x"}',
     json.dumps({"file_id": FID}, ensure_ascii=False),
     "2026-10-24T21:00:00", "2026-10-24T21:05:00", FID))


def node_fid():
    g = c.get(f"{BASE}/api/canvases/{cid}/graph").json()
    for n in g["nodes"]:
        if n["id"] == NID:
            return (n.get("data") or {}).get("fileId")
    return None


try:
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000)

        print("\n① 打开画布 → 最新的 done 任务应把 fileId 回填到节点")
        fid = None
        for i in range(20):
            time.sleep(1)
            fid = node_fid()
            if fid == FID:
                print(f"   第 {i+1}s 回填成功")
                break
        check("fileId 已回填（旧 failed 不再拦路）", fid == FID, repr(fid))

        print("\n② 页面真的渲染出 <video> 且能出画面")
        vid = pg.evaluate("""(nid)=>{
            const n=document.querySelector(`.react-flow__node[data-id="${nid}"]`);
            if(!n) return {found:false};
            const v=n.querySelector('video');
            return {found:!!v, w:v?v.videoWidth:0, h:v?v.videoHeight:0};
        }""", NID)
        check("节点里有 <video>", vid.get("found") is True, str(vid))
        if vid.get("found"):
            check("视频已解码出画面（videoWidth>0）", (vid.get("w") or 0) > 0,
                  f"{vid.get('w')}x{vid.get('h')}")

        print("\n③ 刷新再进一次（确认不是内存态）")
        pg.reload()
        pg.wait_for_selector(".canvas-node", timeout=30000)
        time.sleep(4)
        vid2 = pg.evaluate("""(nid)=>{
            const n=document.querySelector(`.react-flow__node[data-id="${nid}"]`);
            const v=n&&n.querySelector('video');
            return {found:!!v, w:v?v.videoWidth:0};
        }""", NID)
        check("刷新后视频仍在", vid2.get("found") is True and (vid2.get("w") or 0) > 0,
              str(vid2))
        check("无未捕获 JS 异常", len(errs) == 0, str(errs[:1]))

        print("\n④ 旧 failed + 新 running → 生成中卡片必须还在（不能被旧 failed 踢掉）")
        execute("UPDATE tasks SET status='running' WHERE id='rv_new'")
        pg.reload()
        pg.wait_for_selector(".canvas-node", timeout=30000)
        txt = ""
        for _i in range(16):
            time.sleep(0.6)
            txt = pg.evaluate(
                "() => { const n = document.querySelector('.react-flow__node');"
                " return n ? n.innerText.replace(/\\n/g,' | ') : ''; }")
            if "等待中" in txt or "生成中" in txt or "等你确认" in txt:
                break
        check("仍在生成态", ("等待中" in txt or "生成中" in txt or "等你确认" in txt), txt[:80])
        check("没有误显示「生成失败」", "生成失败" not in txt, txt[:80])

        b.close()
finally:
    execute("DELETE FROM tasks WHERE canvas_id=?", (cid,))
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
