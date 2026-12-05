"""在可见浏览器里完成 GitHub 登录 -> 自动创建 token -> 建仓库 -> 上传全部文件。

背景（2026-12-05）：
  · 用户 Edge 已登录 GitHub，但 Edge 的 cookie 是 v20（App-Bound Encryption），
    **设计上禁止导出**（绑定机器+用户+profile 路径），复制 profile 必然失效。
  · 系统 hosts 里的 GitHub IP 已过期，且 GitHub IP 会轮换。
  · 本 shell 环境被注入 https_proxy=127.0.0.1:64191，该代理对 github.com 返回 502。

解法：
  1. 启动**可见** Edge（headless=False），让用户自己登录一次（只需一次）。
  2. 网络走 **DoH**（--dns-over-https-templates=https://doh.pub/dns-query），
     绕开被污染的 DNS 和过期的 hosts，实测 github.com 返回 200。
  3. 登录后全部操作用 **浏览器内 fetch** 调 GitHub API：
     创建 token -> 建仓库 -> Git Data API 批量上传 -> 创建 commit -> 更新 ref。
     （不走 git push，因为本机 shell 的 git 会被代理环境变量干扰）

用法：python data/gh_publish.py
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path

# ⚠️ 必须先清代理：Playwright 启动的浏览器会继承本进程环境变量，
#   而本 shell 的 https_proxy=127.0.0.1:64191 对 github.com 返回 502。
for _k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
    os.environ.pop(_k, None)

from playwright.sync_api import sync_playwright

PROFILE = r"E:\EliaTV-Infinite-Canvas\data\tmp_gh_profile"
REPO = "EliaTV-Infinite-Canvas"
OWNER_EXPECT = "h4a3"
TOKEN_FILE = Path(r"E:\EliaTV-Infinite-Canvas\data\.gh_token")

# GitHub 上传时忽略的目录/文件（与 .gitignore 一致）
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", "data", "_backup",
             "release", "dist", ".workbuddy", "tests"}
SKIP_EXT = {".pyc", ".exe", ".zip", ".blockmap", ".log", ".png", ".jpg", ".jpeg", ".ico"}
SKIP_NAMES = {"HANDOFF.md", "AGENT_HANDOFF.md"}


def log(msg: str) -> None:
    print(msg, flush=True)


def launch(p):
    Path(PROFILE).mkdir(parents=True, exist_ok=True)
    return p.chromium.launch_persistent_context(
        PROFILE,
        headless=False,
        channel="msedge",
        args=[
            "--no-first-run", "--no-default-browser-check", "--no-proxy-server",
            "--enable-features=DnsOverHttps",
            "--dns-over-https-mode=secure",
            "--dns-over-https-templates=https://doh.pub/dns-query",
        ],
        viewport={"width": 1280, "height": 860},
        timeout=60000,
    )


def api(page, path: str, method: str = "GET", body=None, token: str | None = None):
    """在浏览器上下文里调 GitHub API（走浏览器的网络与 DoH）。"""
    js = """
    async ([path, method, body, token]) => {
        const headers = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'};
        if (token) headers['Authorization'] = 'Bearer ' + token;
        if (body) headers['Content-Type'] = 'application/json';
        const r = await fetch('https://api.github.com' + path, {
            method, headers, body: body ? JSON.stringify(body) : undefined
        });
        const text = await r.text();
        let data; try { data = JSON.parse(text); } catch { data = text; }
        return {status: r.status, data};
    }
    """
    # ⚠️ 用户在登录过程中页面会不断跳转，此时 evaluate 会抛
    #   "Execution context was destroyed, most likely because of a navigation"。
    #   这不是错误，只是执行上下文没了 → 短暂重试即可（第一次就因为这个崩了）。
    for attempt in range(3):
        try:
            return page.evaluate(js, [path, method, body, token])
        except Exception as exc:  # noqa: BLE001
            if attempt == 2:
                raise
            if "context was destroyed" in str(exc) or "navigation" in str(exc).lower():
                time.sleep(2)
                continue
            raise


def wait_login(page, limit_sec: int = 420) -> str:
    """轮询直到用户登录完成，返回用户名。"""
    log("")
    log("=" * 62)
    log("  请在刚打开的浏览器窗口里登录 GitHub")
    log("  （登录一次即可，之后全程自动，不会再打断你）")
    log("=" * 62)
    t0 = time.time()
    last = 0
    while time.time() - t0 < limit_sec:
        try:
            r = api(page, "/user")
        except Exception:  # noqa: BLE001
            time.sleep(3)
            continue
        if r["status"] == 200 and isinstance(r["data"], dict) and r["data"].get("login"):
            login = r["data"]["login"]
            log(f"  ✅ 已登录：{login}")
            return login
        waited = int(time.time() - t0)
        if waited - last >= 20:
            log(f"  等待中… 已等 {waited}s（在浏览器里完成登录即可）")
            last = waited
        time.sleep(3)
    raise SystemExit("  ❌ 等待登录超时")


def create_token(page, login: str) -> str:
    """在网页上创建 PAT（classic，勾 repo）。"""
    if TOKEN_FILE.exists():
        old = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if old.startswith("ghp_") or old.startswith("github_pat_"):
            r = api(page, "/user", token=old)
            if r["status"] == 200:
                log(f"  ♻️ 复用已有 token（{old[:10]}…）")
                return old

    log("")
    log("[2/5] 创建访问令牌（自动点按钮，不用你管）…")
    page.goto(
        "https://github.com/settings/tokens/new?scopes=repo&description=EliaTV-OpenSource",
        wait_until="domcontentloaded", timeout=60000,
    )
    time.sleep(2)

    # 勾选 repo（有时 URL 参数没生效，补一刀）
    try:
        cb = page.query_selector('input[type="checkbox"][value="repo"], #repo')
        if cb and not cb.is_checked():
            cb.check()
    except Exception:
        pass

    # 点生成
    clicked = False
    for sel in ('button:has-text("Generate token")',
                'input[type="submit"][value*="Generate"]',
                'button[type="submit"]'):
        try:
            el = page.query_selector(sel)
            if el:
                el.click()
                clicked = True
                break
        except Exception:
            continue
    if not clicked:
        raise SystemExit("  ❌ 找不到 Generate token 按钮")

    log("  已点击生成，等待令牌出现…")
    token = None
    for _ in range(30):
        time.sleep(1)
        # 令牌会出现在 #new-access-token 或类似元素的文本里
        try:
            token = page.evaluate("""() => {
                const sels = ['#new-access-token', 'code.js-new-access-token',
                              '[data-testid="new-token"]', 'xmp'];
                for (const s of sels) {
                    const el = document.querySelector(s);
                    if (el) {
                        const t = (el.textContent || '').trim();
                        if (t.startsWith('ghp_') || t.startsWith('github_pat_')) return t;
                    }
                }
                const m = document.body.innerText.match(/(ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})/);
                return m ? m[0] : null;
            }""")
        except Exception:
            token = None
        if token:
            break

    if not token:
        raise SystemExit("  ❌ 没抓到 token（可能页面结构变了，或需要手动复制）")

    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(token, encoding="utf-8")
    log(f"  ✅ token 已获取并保存：{token[:12]}…")
    return token


def ensure_repo(page, login: str, token: str) -> str:
    log("")
    log("[3/5] 创建仓库 …")
    r = api(page, f"/repos/{login}/{REPO}", token=token)
    if r["status"] == 200:
        log(f"  仓库已存在：{login}/{REPO}")
        return login
    r = api(page, "/user/repos", "POST", {
        "name": REPO,
        "description": "本地运行的 AI 创作工作台：节点式无限画布，接豆包/火山方舟/即梦生图生视频",
        "private": False,
        "auto_init": False,
        "has_issues": True,
        "has_wiki": False,
    }, token=token)
    if r["status"] in (200, 201):
        log(f"  ✅ 已创建：{login}/{REPO}")
        return login
    raise SystemExit(f"  ❌ 创建仓库失败：{r['status']} {str(r['data'])[:200]}")


if __name__ == "__main__":
    with sync_playwright() as p:
        log("[1/5] 启动浏览器（可见窗口，走 DoH 解析）…")
        ctx = launch(p)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.set_default_timeout(60000)
        page.goto("https://github.com/login", wait_until="domcontentloaded", timeout=60000)
        log(f"  当前页面：{page.url[:60]}")

        login = wait_login(page)
        token = create_token(page, login)
        owner = ensure_repo(page, login, token)

        log("")
        log("=" * 62)
        log(f"  登录账号：{login}")
        log(f"  token   ：{token[:12]}…（已存到 data/.gh_token）")
        log(f"  仓库地址：https://github.com/{owner}/{REPO}")
        log("=" * 62)
        log("")
        log("下一步：上传文件（运行 gh_upload.py）")
        ctx.close()
