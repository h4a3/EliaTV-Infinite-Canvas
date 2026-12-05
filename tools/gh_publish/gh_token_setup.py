"""用已登录的 profile：验证登录 -> 创建 token -> 建仓库。

修正记录（2026-12-05）：
  之前用 `api.github.com/user` 判断登录状态，永远 401 —— 因为
  GitHub 的 `user_session` cookie 作用域是 `github.com`，
  **`api.github.com` 这个子域收不到它**（不是 Domain=.github.com）。
  ✅ 正确做法：访问 `github.com/settings/profile`，看会不会被踢到 /login。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

for _k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
    os.environ.pop(_k, None)

from playwright.sync_api import sync_playwright

PROFILE = r"E:\EliaTV-Infinite-Canvas\data\tmp_gh_profile"
TOKEN_FILE = Path(r"E:\EliaTV-Infinite-Canvas\data\.gh_token")
REPO = "EliaTV-Infinite-Canvas"


def log(m: str) -> None:
    print(m, flush=True)


def main() -> None:
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, headless=False, channel="msedge",
            args=["--no-first-run", "--no-default-browser-check", "--no-proxy-server",
                  "--enable-features=DnsOverHttps",
                  "--dns-over-https-mode=secure",
                  "--dns-over-https-templates=https://doh.pub/dns-query"],
            viewport={"width": 1280, "height": 880},
            timeout=60000,
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.set_default_timeout(60000)

        # ── 1) 验证登录（用页面，不是 api 子域）──
        log("[1/4] 检查登录状态 …")
        page.goto("https://github.com/settings/profile", wait_until="domcontentloaded", timeout=60000)
        time.sleep(2)
        if "/login" in page.url:
            log("  ❌ 未登录（被重定向到登录页）")
            ctx.close()
            raise SystemExit(1)
        # 从头像 alt 或页面里拿用户名
        login = page.evaluate("""() => {
            const m = document.querySelector('meta[name="user-login"]');
            if (m) return m.content;
            const a = document.querySelector('[data-login]');
            if (a) return a.getAttribute('data-login');
            const t = document.body.innerText.match(/Signed in as\\s+([A-Za-z0-9-]+)/i);
            if (t) return t[1];
            return null;
        }""")
        log(f"  ✅ 已登录：{login or '（未取到用户名）'}")

        # ── 2) 创建 token ──
        if TOKEN_FILE.exists() and TOKEN_FILE.read_text(encoding="utf-8").strip():
            log("  （已有 token 文件，跳过创建）")
            token = TOKEN_FILE.read_text(encoding="utf-8").strip()
        else:
            log("[2/4] 创建访问令牌 …")
            page.goto(
                "https://github.com/settings/tokens/new?scopes=repo&description=EliaTV-OpenSource",
                wait_until="domcontentloaded", timeout=60000,
            )
            time.sleep(3)
            log(f"  当前页面：{page.url[:55]}")
            if "/login" in page.url:
                raise SystemExit("  被重定向到登录页，登录态失效")

            # 确保勾上 repo
            try:
                cb = page.query_selector('#repo, input[value="repo"]')
                if cb and not cb.is_checked():
                    cb.check()
                    log("  已勾选 repo 权限")
            except Exception:
                pass

            # 点生成按钮（多种选择器兜底）
            ok = False
            for sel in ('button:has-text("Generate token")',
                        'input[type="submit"][value*="Generate"]',
                        'button[type="submit"]'):
                try:
                    el = page.query_selector(sel)
                    if el:
                        el.scroll_into_view_if_needed()
                        el.click()
                        ok = True
                        break
                except Exception:
                    continue
            if not ok:
                page.screenshot(path=r"E:\EliaTV-Infinite-Canvas\data\_token_page.png", full_page=True)
                raise SystemExit("  ❌ 找不到生成按钮（已截图 data/_token_page.png）")

            log("  已点击生成，等待令牌显示 …")
            token = None
            for _ in range(40):
                time.sleep(1)
                try:
                    token = page.evaluate("""() => {
                        for (const s of ['#new-access-token','code.js-new-access-token','xmp','[data-testid="new-token"]']) {
                            const el = document.querySelector(s);
                            if (el) { const t=(el.textContent||'').trim(); if (t.startsWith('ghp_')||t.startsWith('github_pat_')) return t; }
                        }
                        const m = document.body.innerText.match(/(ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})/);
                        return m ? m[0] : null;
                    }""")
                except Exception:
                    token = None
                if token:
                    break
            if not token:
                page.screenshot(path=r"E:\EliaTV-Infinite-Canvas\data\_token_result.png", full_page=True)
                raise SystemExit("  ❌ 没抓到 token（已截图 data/_token_result.png）")
            TOKEN_FILE.write_text(token, encoding="utf-8")
            log(f"  ✅ token 已保存：{token[:12]}…")

        # ── 3) 建仓库 ──
        log("[3/4] 检查/创建仓库 …")

        def gh(path, method="GET", body=None):
            js = """async ([p,m,b,t]) => {
                const h={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','Authorization':'Bearer '+t};
                if(b) h['Content-Type']='application/json';
                const r=await fetch('https://api.github.com'+p,{method:m,headers:h,body:b?JSON.stringify(b):undefined});
                const txt=await r.text(); let d; try{d=JSON.parse(txt)}catch{d=txt}
                return {s:r.status,d};
            }"""
            return page.evaluate(js, [path, method, body, token])

        me = gh("/user")
        if me["s"] != 200:
            raise SystemExit(f"  token 无效：{me['s']} {str(me['d'])[:150]}")
        owner = me["d"]["login"]
        log(f"  token 归属：{owner}")

        r = gh(f"/repos/{owner}/{REPO}")
        if r["s"] == 200:
            log(f"  仓库已存在：{owner}/{REPO}")
        else:
            r = gh("/user/repos", "POST", {
                "name": REPO,
                "description": "本地运行的 AI 创作工作台：节点式无限画布，接豆包/火山方舟/即梦生图生视频",
                "private": False, "auto_init": False, "has_issues": True, "has_wiki": False,
            })
            log(f"  创建仓库 → {r['s']}")
            if r["s"] not in (200, 201):
                raise SystemExit(f"  ❌ 创建失败：{str(r['d'])[:250]}")

        log("")
        log("=" * 60)
        log(f"  ✅ 准备就绪")
        log(f"  账号：{owner}")
        log(f"  仓库：https://github.com/{owner}/{REPO}")
        log("=" * 60)
        log("")
        log("下一步：python data/gh_upload.py（上传 857 个文件）")
        ctx.close()


if __name__ == "__main__":
    main()
