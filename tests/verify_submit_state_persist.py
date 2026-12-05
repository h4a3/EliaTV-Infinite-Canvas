# -*- coding: utf-8 -*-
"""回归：提交幂等键「持久化 + 结果未知时复用」。

对齐 BeefTV 的 `taskClientOperationId` / `generationSubmissionState`。
用户 2026-10-23 审计结论：幂等键只存 `useRef` 的话**刷新即丢**，
而「发出去了、响应没回来」恰恰最容易伴随刷新 → 用户重试就变成第二个任务、重复扣费。

本测试**不消耗豆包额度**：用 Playwright 拦截并 abort `/api/generate/image`，
只在请求体里读 `client_op_id`。

覆盖：
  ① 提交失败（网络中断）→ 节点 meta 写入 op id + 状态 unknown
  ② 刷新页面 → op id / 状态仍在（说明真的落到库里了，不是内存）
  ③ 再点生成 → **复用同一个 op id**（后端会去重，不会重复出图）
  ④ 明确被拒（4xx）→ 清掉 op id，下次才是新任务
"""
import sys
import time
import json
import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=30)
ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


def node_meta(cid, nid):
    g = c.get(f"{BASE}/api/canvases/{cid}/graph").json()
    for n in g["nodes"]:
        if n["id"] == nid:
            return (n.get("data") or {}).get("meta") or {}
    return {}


cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_submitstate", "ratio": "16:9"}).json()
cid = cv["id"]
NID = "img1"
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [{"id": NID, "type": "image", "position": {"x": -150, "y": -100},
               "data": {"title": "图片节点 1", "content": "一只橘猫", "fileId": None,
                        "meta": {}, "width": 320, "height": 320}}],
    "edges": [], "viewport": {"x": 600, "y": 400, "zoom": 1}, "baseRevision": 0}).raise_for_status()

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1200, "height": 820})
        sent = []

        def arm(status=None):
            """拦截生图请求：记录 body；status=None 时直接 abort（模拟断网）。"""
            def handler(route):
                try:
                    sent.append(json.loads(route.request.post_data or "{}"))
                except Exception:
                    sent.append({})
                if status is None:
                    route.abort()
                else:
                    route.fulfill(status=status, content_type="application/json",
                                  body=json.dumps({"detail": "服务端拒绝（测试）"}))
            pg.route("**/api/generate/image", handler)

        pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000)
        time.sleep(3.0)

        def click_generate():
            """选中节点 → 点生成按钮（composer 只在选中时出现）"""
            pg.click(".react-flow__node .canvas-node")
            time.sleep(0.6)
            btn = pg.query_selector('button.composer-send[title^="生成图片"]')
            if not btn:
                return False
            btn.click()
            time.sleep(1.2)
            return True

        # ── ① 断网 → unknown ────────────────────────────
        print("① 提交时断网（abort）")
        arm(None)
        if not click_generate():
            print("   找不到生成按钮，跳过"); b.close(); sys.exit(1)
        check("发出了请求", len(sent) >= 1, f"{len(sent)} 次")
        first_op = (sent[0].get("client_op_id") or "") if sent else ""
        check("请求带 client_op_id", bool(first_op), first_op[:36])
        time.sleep(1.0)
        meta = node_meta(cid, NID)
        check("meta 里存了 op id", meta.get("taskClientOperationId") == first_op,
              str(meta.get("taskClientOperationId"))[:36])
        check("meta 状态 = unknown", meta.get("generationSubmissionState") == "unknown",
              str(meta.get("generationSubmissionState")))

        # ── ② 刷新后仍在 ────────────────────────────────
        print("\n② 刷新页面")
        pg.unroute("**/api/generate/image")
        pg.reload()
        pg.wait_for_selector(".canvas-node", timeout=30000)
        time.sleep(3.0)
        meta2 = node_meta(cid, NID)
        check("刷新后 op id 仍在（已落库）",
              meta2.get("taskClientOperationId") == first_op)
        check("刷新后状态仍是 unknown",
              meta2.get("generationSubmissionState") == "unknown")

        # ── ③ 再点 → 复用同一个 op id ───────────────────
        print("\n③ 再次点击生成（模拟用户重试）")
        arm(None)
        before = len(sent)
        if not click_generate():
            print("   按钮不可用"); b.close(); sys.exit(1)
        time.sleep(0.8)
        check("又发了一次", len(sent) > before, f"共 {len(sent)} 次")
        second_op = sent[-1].get("client_op_id") if sent else ""
        check("复用同一个 op id（后端会去重，不会重复出图）",
              second_op == first_op, f"{str(second_op)[:36]}")

        # ── ④ 明确被拒（409）→ 清掉 op id ───────────────
        print("\n④ 服务端明确拒绝（409）")
        pg.unroute("**/api/generate/image")
        arm(409)
        before = len(sent)
        if not click_generate():
            print("   按钮不可用"); b.close(); sys.exit(1)
        time.sleep(1.0)
        meta3 = node_meta(cid, NID)
        check("409 后 op id 被清掉（下次才是新任务）",
              not meta3.get("taskClientOperationId"),
              str(meta3.get("taskClientOperationId"))[:36])
        check("状态 = rejected", meta3.get("generationSubmissionState") == "rejected",
              str(meta3.get("generationSubmissionState")))

        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
