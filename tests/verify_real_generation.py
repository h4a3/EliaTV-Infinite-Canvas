# -*- coding: utf-8 -*-
"""**真实**端到端生成验证（会消耗 1 次豆包生图额度）。

前面的自检都在拦截请求、不花钱；这个脚本是最后一道「真的能用吗」：
  1. 等到有可用账号（读 accounts.json 的 cooldown_until）
  2. 新建画布 + 图片节点（带提示词）
  3. **在浏览器里点「生成」按钮**（走真实 UI，不是直接打接口）
  4. 等任务完成 → 校验：DB 有 file_id、文件在磁盘、页面 <img> 真的加载出来
  5. 校验提交状态 meta 变成 accepted（幂等键已清空）

⚠️ 账号冷却中会等待（最多 WAIT_ACCOUNT 秒）；等不到就明确报出来，
   不要把它记成「代码失败」。
"""
import json
import os
import sys
import time
import datetime
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
ACCOUNTS = Path("E:/doudoudoubao/accounts/accounts.json")
WAIT_ACCOUNT = 180
WAIT_TASK = 240

c = httpx.Client(trust_env=False, timeout=30)
ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


def wait_account() -> str | None:
    t0 = time.time()
    while time.time() - t0 < WAIT_ACCOUNT:
        try:
            d = json.loads(ACCOUNTS.read_text(encoding="utf-8"))
        except Exception:
            d = {"accounts": []}
        now = datetime.datetime.now().astimezone()
        for a in d.get("accounts", []):
            cd = a.get("cooldown_until") or ""
            avail = (not cd) or (datetime.datetime.fromisoformat(cd) <= now)
            if avail and a.get("status") == "active":
                return a["id"]
        time.sleep(5)
    return None


print("① 等待可用豆包账号…")
acc = wait_account()
if not acc:
    print("   ✗ 没有可用账号（都在冷却/quarantine）—— 这是上游限制，不是代码问题")
    print("   稍后重跑本脚本即可。")
    sys.exit(2)
print(f"   使用账号 {acc}")

print("\n② 建测试画布 + 图片节点")
cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_selfcheck_live", "ratio": "1:1"}).json()
cid = cv["id"]
NID = "live_img"
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [{"id": NID, "type": "image", "position": {"x": -160, "y": -160},
               "data": {"title": "图片节点 1", "content": "一只橘猫坐在窗台上，阳光",
                        "fileId": None, "meta": {}, "width": 320, "height": 320}}],
    "edges": [], "viewport": {"x": 600, "y": 420, "zoom": 1}, "baseRevision": 0}).raise_for_status()
print(f"   canvas={cid}")

def node_row():
    g = c.get(f"{BASE}/api/canvases/{cid}/graph").json()
    for n in g["nodes"]:
        if n["id"] == NID:
            return n["data"]
    return {}

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1200, "height": 820})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000)
        time.sleep(3)

        print("\n③ 在浏览器里点击「生成」")
        pg.click(".react-flow__node .canvas-node")
        time.sleep(0.6)
        btn = pg.query_selector('button.composer-send[title^="生成图片"]')
        check("找到生成按钮", btn is not None)
        if not btn:
            b.close(); sys.exit(1)
        btn.click()
        # ⚠️ 画布保存是**防抖**的：点完立刻查后端可能还没落库（我第一次就误判了）。
        #    给 2 秒让自动保存跑完再断言。
        time.sleep(2)
        d0 = node_row()
        st0 = (d0.get("meta") or {}).get("generationSubmissionState")
        # ⚠️ 2 秒后提交通常已完成 → 状态是 accepted、op id 按设计已清空，
        #    所以这里只断言「状态机制被写入过」，不能要求 op id 还在。
        check("提交状态已写入 meta（submitting/accepted）", st0 in ("submitting", "accepted"), str(st0))

        print("\n④ 等生成完成（最多 %ds）" % WAIT_TASK)
        t0 = time.time()
        fid = ""
        status = ""
        while time.time() - t0 < WAIT_TASK:
            tasks = c.get(f"{BASE}/api/tasks?canvas_id={cid}").json().get("tasks", [])
            mine = [t for t in tasks if t.get("source_node_id") == NID]
            if mine:
                mine.sort(key=lambda x: x.get("created_at") or "")
                t = mine[-1]
                status = t.get("status", "")
                fid = ((t.get("result") or {}).get("file_id") or "") if isinstance(t.get("result"), dict) else ""
                if status in ("done", "failed"):
                    print(f"   任务 {t['id']} → {status}")
                    if status == "failed":
                        print("   error:", str(t.get("error"))[:220])
                    break
            time.sleep(4)

        check("任务成功", status == "done", f"status={status}")
        check("结果带 file_id", bool(fid), fid)

        # 文件真的落盘
        if fid:
            g = c.get(f"{BASE}/api/files/{fid}/raw")
            check("文件可访问且非空", g.status_code == 200 and len(g.content) > 1024,
                  f"HTTP {g.status_code} {len(g.content)}B")

        # 节点数据回填
        time.sleep(2)
        d1 = node_row()
        check("节点已绑定 fileId", d1.get("fileId") == fid, str(d1.get("fileId")))
        meta1 = d1.get("meta") or {}
        check("提交状态 = accepted", meta1.get("generationSubmissionState") == "accepted",
              str(meta1.get("generationSubmissionState")))
        check("成功后 op id 已清空", not meta1.get("taskClientOperationId"),
              str(meta1.get("taskClientOperationId")))

        # 页面真的显示出图片
        time.sleep(2)
        shown = pg.evaluate("""()=>{
            const a=[...document.querySelectorAll('.react-flow__node img')];
            return a.some(i=>i.naturalWidth>0);
        }""")
        check("页面 <img> 真的加载出来", shown is True)
        check("无未捕获 JS 异常", len(errs) == 0, str(errs[:2]))

        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("真实生成链路可用 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
