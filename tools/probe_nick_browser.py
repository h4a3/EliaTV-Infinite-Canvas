"""验证：用 Playwright 注入 cookie 后，在浏览器上下文里能否拿到豆包昵称。

思路：/api/user/info 需要 a_bogus 签名，纯 HTTP 会 401；
但在真实页面上下文里 fetch，字节的 hook 会自动注入签名。
"""
import asyncio
import json
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(r"E:\doudoudoubao")
acc_id = sys.argv[1] if len(sys.argv) > 1 else "acc01"
sess = ROOT / "accounts" / acc_id / ".doubao_session.json"
d = json.loads(sess.read_text(encoding="utf-8"))
cookies = d.get("cookies", {})

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36")


async def main():
    pw = await async_playwright().start()
    b = await pw.chromium.launch(headless=True)
    ctx = await b.new_context(user_agent=UA, locale="zh-CN")
    # 注入会话 cookie（豆包主域 + 子域）
    pw_cookies = []
    for k, v in cookies.items():
        if not v:
            continue
        for dom in (".doubao.com", "www.doubao.com"):
            pw_cookies.append({
                "name": k, "value": str(v), "domain": dom, "path": "/",
                "httpOnly": False, "secure": True, "sameSite": "Lax",
            })
    await ctx.add_cookies(pw_cookies)

    page = await ctx.new_page()
    try:
        await page.goto("https://www.doubao.com/chat/", wait_until="domcontentloaded",
                        timeout=45000)
        await page.wait_for_timeout(4000)

        # ① 页面上下文里 fetch /api/user/info
        res = await page.evaluate("""async () => {
          try {
            const r = await fetch('/api/user/info', {
              credentials: 'include',
              headers: { 'Accept': 'application/json, text/plain, */*' },
            });
            const t = await r.text();
            return { status: r.status, body: t.slice(0, 800) };
          } catch (e) { return { status: -1, body: String(e) }; }
        }""")
        print("① /api/user/info →", res.get("status"))
        print("   body:", res.get("body", "")[:400])

        # ② 从 DOM 找头像/昵称（备用路径）
        dom = await page.evaluate("""() => {
          const sels = ['[class*=avatar]','[class*=nickname]','[class*=user-name]',
                        '[class*=userName]','[class*=profile]'];
          const out = [];
          for (const s of sels) {
            document.querySelectorAll(s).forEach(el => {
              const t = (el.innerText || '').trim();
              const alt = el.getAttribute('alt') || '';
              if (t || alt) out.push({ sel: s, text: t.slice(0, 40), alt: alt.slice(0, 40) });
            });
          }
          return out.slice(0, 10);
        }""")
        print("② DOM 候选:")
        for x in dom:
            print("   ", x)
    finally:
        await b.close()
        await pw.stop()


asyncio.run(main())
