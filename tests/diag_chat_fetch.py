# -*- coding: utf-8 -*-
"""诊断 AI 对话框 "Failed to fetch"。

分两层验证：
  A. 在页面上下文里直接 fetch('/api/chat/stream') —— 排除 UI 逻辑，只看网络层。
  B. 走真 UI：点 dock 按钮 → 填输入框 → 回车，看是否同样失败。

两层都监听 requestfailed，把 Chrome 的 net::ERR_XXX 打出来（这是最直接的证据）。
"""
import json
import sys
import time
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"

failures = []
responses = []


def log(msg):
    print(msg, flush=True)


def main():
    # 建一个临时画布，避免动用户的库
    req = urllib.request.Request(BASE + "/api/canvases", method="POST",
                                 data=json.dumps({"name": "__diag_chat__"}).encode(),
                                 headers={"Content-Type": "application/json"})
    cid = json.loads(urllib.request.urlopen(req, timeout=15).read())["id"]
    log(f"临时画布 {cid}")

    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 900})

            def on_failed(r):
                failures.append({"url": r.url, "err": r.failure})
                log(f"  [requestfailed] {r.url} -> {r.failure}")

            pg.on("requestfailed", on_failed)
            pg.on("console", lambda m: log(f"  [console.{m.type}] {m.text}")
                  if m.type in ("error", "warning") else None)
            pg.on("response", lambda r: responses.append((r.status, r.url))
                  if "/api/chat" in r.url else None)

            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.wait_for_timeout(4000)

            # ── A. 页面内裸 fetch（绕过 UI，只看网络层）─────────────────
            log("\n=== A. 页面内裸 fetch('/api/chat/stream') ===")
            res = pg.evaluate("""async () => {
              try {
                const t0 = performance.now();
                const r = await fetch('/api/chat/stream', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({ model: 'custom:6d5e9d40e6dc',
                                         prompt: '只回复两个字：你好',
                                         history: [], images: null,
                                         max_tokens: 64, canvas_id: '' }),
                });
                if (!r.ok) return { ok: false, stage: 'http', status: r.status,
                                     body: (await r.text()).slice(0, 300) };
                const txt = await r.text();
                return { ok: true, status: r.status, ms: Math.round(performance.now() - t0),
                         body: txt.slice(0, 500) };
              } catch (e) {
                return { ok: false, stage: 'fetch', name: e.name, message: e.message };
              }
            }""")
            log(json.dumps(res, ensure_ascii=False, indent=2))

            # ── B. 走真 UI ────────────────────────────────────────────
            log("\n=== B. 走真 UI（dock 按钮 → 输入框 → 回车）===")
            btn = pg.query_selector("[data-ai-dock-btn]")
            log(f"  dock 按钮存在: {bool(btn)}")
            if btn:
                btn.click()
                pg.wait_for_timeout(1200)
            # 先选模型：点正方体 → 面板里点第一条（chat 类）
            cube = pg.query_selector('button.ds-tool[title="选择模型"]')
            log(f"  模型按钮存在: {bool(cube)}")
            if cube:
                cube.click()
                pg.wait_for_timeout(1500)
                first = pg.query_selector('.mp-list .mp-item')
                log(f"  面板首项存在: {bool(first)}"
                    + (f" ({first.inner_text().strip()})" if first else ""))
                if first:
                    first.click()
                    pg.wait_for_timeout(800)

            ta = pg.query_selector('textarea[placeholder^="开始你的创作"]')
            log(f"  输入框存在: {bool(ta)}")
            if ta:
                ta.click()
                ta.type("只回复两个字：你好", delay=20)
                pg.wait_for_timeout(300)
                pg.keyboard.press("Enter")
                for _ in range(30):
                    pg.wait_for_timeout(1000)
                    txt = pg.inner_text("aside")
                    if "⚠️" in txt or "Failed to fetch" in txt:
                        break
                    if txt.strip().endswith("你好"):
                        break
                tail = pg.inner_text("aside")[-400:]
                log("  对话栏尾部：\n" + tail)

            log("\n=== 汇总 ===")
            log(f"  /api/chat 响应: {responses}")
            log(f"  requestfailed: {failures}")
            b.close()
    finally:
        try:
            r = urllib.request.Request(f"{BASE}/api/canvases/{cid}", method="DELETE")
            urllib.request.urlopen(r, timeout=10)
            log(f"已清理临时画布 {cid}")
        except Exception as e:  # noqa: BLE001
            log(f"清理失败（请手动删 {cid}）: {e}")


if __name__ == "__main__":
    main()
