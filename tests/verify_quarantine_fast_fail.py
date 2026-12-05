# -*- coding: utf-8 -*-
"""回归：**所有豆包账号都被风控隔离时，立刻提示，不要排队空等**。

用户 2026-10-23 原话：「确认豆包所有账号处于风控隔离直接提示，不要继续生成等待了」。

隔离期长达数小时，让任务挂着「排队中，等待可用账号…」一直转毫无意义。
本测试验两件事：
  ① `all_quarantined()` 判定正确（单元级，不动真实账号）
  ② 真实提交时**立刻**失败并给出可行动的提示（端到端）
     —— 当前真实账号正好都在隔离中；如果不在，测试会说明原因并跳过 ②，
        不会误报成代码问题。
"""
import os
import sys
import time
from datetime import timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import httpx  # noqa: E402

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=60)
ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


# ══ ① 单元级：all_quarantined 判定 ═══════════════════════════════════════
print("① pool.all_quarantined() 判定")
from backend.hub.account_pool import (  # noqa: E402
    STATUS_ACTIVE, STATUS_QUARANTINE, Account, AccountPool,
)

from datetime import datetime as _dt  # noqa: E402

def _in_minutes(m: int) -> str:
    return (_dt.now().astimezone() + timedelta(minutes=m)).isoformat()


pool = AccountPool()
pool.accounts = [
    Account(id="a1", nickname="A1", status=STATUS_QUARANTINE,
            cooldown_until=_in_minutes(60)),
]
allq, secs = pool.all_quarantined()
check("全员隔离 → True", allq is True)
check("给出恢复秒数", secs > 3000, f"{int(secs)}s")

pool.accounts = [
    Account(id="a1", nickname="A1", status=STATUS_QUARANTINE,
            cooldown_until=_in_minutes(60)),
    Account(id="a2", nickname="A2", status=STATUS_ACTIVE),
]
allq2, _ = pool.all_quarantined()
check("有一个可用账号 → False（不该拦）", allq2 is False)

pool.accounts = [Account(id="a1", nickname="A1", status=STATUS_ACTIVE)]
allq3, _ = pool.all_quarantined()
check("全可用 → False", allq3 is False)

pool.accounts = []
allq4, _ = pool.all_quarantined()
check("没有账号 → False（那是「没登录」，不是隔离）", allq4 is False)


# ══ ② 端到端：真实提交立刻失败 ════════════════════════════════════════
print("\n② 真实提交：全员隔离时立刻失败")
# 账号状态在 hub 的 /api/state（不是 /api/hub/accounts —— 那个路由不存在）
state = c.get(f"{BASE}/hub/api/state").json()
accs = state.get("accounts", []) if isinstance(state, dict) else []
quarantined = [a for a in accs if a.get("status") == "quarantine"]
usable = [a for a in accs if a.get("status") != "quarantine"]
print(f"   当前账号：隔离 {len(quarantined)} / 可用 {len(usable)}")

if not (accs and not usable):
    print("   → 当前没有「全员隔离」的状态，跳过端到端部分（不是代码问题）")
else:
    cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_quar", "ratio": "16:9"}).json()
    cid = cv["id"]
    try:
        t0 = time.time()
        r = c.post(f"{BASE}/api/generate/video", json={
            "canvas_id": cid, "source_node_id": "q1", "provider": "doubao",
            "prompt": "隔离测试", "duration": 5, "ratio": "16:9",
            "model": "seedance_v2.0", "ref_file_ids": [], "clarity": "",
            "audio": False, "count": 1, "force": True,
            "client_op_id": f"quar_{int(time.time()*1000)}",
        })
        elapsed = time.time() - t0
        j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        err = str(j.get("error") or "")
        check("提交**很快**返回（没排队等）", elapsed < 8, f"{elapsed:.1f}s")
        check("任务状态 = failed", j.get("status") == "failed", str(j.get("status")))
        check("提示里说明是风控隔离", "隔离" in err, err[:80])
        check("提示里给出可行动建议", ("账号池" in err) or ("稍后" in err), err[:80])
        # 不应再挂着 running/queued
        rows = c.get(f"{BASE}/api/tasks?canvas_id={cid}").json().get("tasks", [])
        stuck = [t for t in rows if t.get("status") in ("running", "queued")]
        check("没有残留的 running/queued 任务", not stuck, f"{len(stuck)} 条")
    finally:
        c.delete(f"{BASE}/api/canvases/{cid}")

    print("\n③ 浏览器：用户点「生成」后应立刻看到这句话")
    from playwright.sync_api import sync_playwright  # noqa: E402
    cv2 = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_quar_ui", "ratio": "16:9"}).json()
    cid2 = cv2["id"]
    try:
        c.put(f"{BASE}/api/canvases/{cid2}/graph", json={
            "nodes": [{"id": "qv", "type": "video", "position": {"x": -160, "y": -120},
                       "data": {"title": "视频节点", "content": "让画面动起来", "fileId": None,
                                "meta": {}, "width": 420, "height": 240}}],
            "edges": [], "viewport": {"x": 600, "y": 400, "zoom": 1}}).raise_for_status()
        with sync_playwright() as pw:
            b2 = pw.chromium.launch()
            pg = b2.new_page(viewport={"width": 1200, "height": 820})
            pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{cid2}")
            pg.wait_for_selector(".canvas-node", timeout=30000)
            time.sleep(3)
            pg.click('.react-flow__node[data-id="qv"] .canvas-node')
            time.sleep(0.8)
            btn = pg.query_selector('button.composer-send[title^="开始生成"]')
            check("找到生成按钮", btn is not None)
            if btn:
                btn.click()
                # 失败卡片/错误条最多几秒内出现
                txt = ""
                for _ in range(12):
                    time.sleep(0.5)
                    txt = pg.evaluate("""()=>{
                        const n=document.querySelector('.react-flow__node[data-id="qv"]');
                        return n ? n.innerText.replace(/\\n/g,' ') : '';
                    }""")
                    if "隔离" in txt:
                        break
                check("节点上出现了「风控隔离」提示", "隔离" in txt, txt[:110])
                check("没有一直卡在「生成中」", "生成中" not in txt, txt[:80])
            b2.close()
    finally:
        c.delete(f"{BASE}/api/canvases/{cid2}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
