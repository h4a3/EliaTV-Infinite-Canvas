# -*- coding: utf-8 -*-
"""用 acc01 的 API cookies 打开豆包会话页并回复「开始生成视频」。

与 `open_manual_confirm_in_browser` 同样的做法：
persistent context + add_cookies（API 的 .doubao_session.json 里的 cookies）。

⚠️ 不复用 `accounts/<id>/browser` 那个 profile —— 后端正在用它，
   同一 profile 不能被两个浏览器同时打开（会锁）。
   所以这里用**临时 profile + 注入 cookies**。
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

CONV = sys.argv[1] if len(sys.argv) > 1 else "38447779832296450"
ACCOUNT = sys.argv[2] if len(sys.argv) > 2 else "acc01"
SESSION = Path(r"E:\doudoudoubao\accounts") / ACCOUNT / ".doubao_session.json"
TMP_PROFILE = Path(r"E:\EliaTV-Infinite-Canvas\.tmp_browser_profile")

SET_INPUT = """
() => {
  const e = document.querySelector('[contenteditable=true].ProseMirror');
  if (!e) return false;
  e.focus();
  e.innerHTML = '<p>开始生成视频</p>';
  e.dispatchEvent(new InputEvent('input', {
    bubbles: true, inputType: 'insertText', data: '开始生成视频',
  }));
  return e.innerText;
}
"""

cookies = json.loads(SESSION.read_text(encoding="utf-8")).get("cookies") or {}
pw_cookies = [
    {"name": str(k), "value": str(v), "domain": ".doubao.com", "path": "/"}
    for k, v in cookies.items() if k and v
]
print(f"注入 {len(pw_cookies)} 个 cookie（{ACCOUNT}）")

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        str(TMP_PROFILE), headless=True, viewport={"width": 1400, "height": 900},
        args=["--no-first-run", "--disable-blink-features=AutomationControlled"])
    if pw_cookies:
        ctx.add_cookies(pw_cookies)
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.goto(f"https://www.doubao.com/chat/{CONV}",
            wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(10000)
    body = pg.locator("body").inner_text()
    print("已登录:", "登录" not in body[:400])
    print("输入:", pg.evaluate(SET_INPUT))
    time.sleep(1.5)
    # ⚠️ tiptap 里 Enter 可能只换行、不发送 → 找发送按钮点它
    sent = False
    for sel in ["button[aria-label*='发送']", "button[class*='send']",
                "[data-testid*='send']", "button:has-text('发送')"]:
        loc = pg.locator(sel).last
        if loc.count():
            try:
                loc.click(timeout=3000)
                sent = True
                print("已点发送按钮:", sel)
                break
            except Exception:
                pass
    if not sent:
        pg.keyboard.press("Enter")
        print("回车发送（未找到发送按钮）")
    time.sleep(8)
    print("发送后:", pg.locator("body").inner_text()[-220:].replace("\n", " | "))
    ctx.close()
