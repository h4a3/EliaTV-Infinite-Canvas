"""自动识别豆包账号昵称。

背景：豆包的 `/api/user/info` 需要 a_bogus 签名，纯 HTTP 会 401。
但 `/passport/account/info` 在**浏览器上下文**里可以正常返回，字段形如：

    {"data": {
        "user_id_str": "675532325268794",
        "screen_name": "Admin",                       ← 昵称
        "avatar_url": "https://p9-passport...",
        ...
    }}

所以这里用 Playwright 起一个临时浏览器、注入账号 cookie、在页面上下文里
fetch 该接口，取出 screen_name。登录是低频操作，多花十几秒可以接受。

用法：
    from .nickname import fetch_nickname
    name = fetch_nickname(cookies)      # 失败返回 ""，调用方不要因此中断流程
"""
from __future__ import annotations

import json
from typing import Any, Dict

# 与 doubao2api 里一致的 UA
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36"
)

# 拿昵称只用到这一个接口；它不需要 a_bogus，但必须在同源页面里请求
INFO_URL = "https://www.doubao.com/passport/account/info"

# 昵称字段按优先级
NAME_KEYS = ("screen_name", "nickname", "nick_name", "name", "user_name")


def _pick_name(data: Dict[str, Any]) -> str:
    for k in NAME_KEYS:
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def fetch_nickname(cookies: Dict[str, str], timeout_ms: int = 45000) -> str:
    """用浏览器上下文取豆包昵称；任何失败都返回空串（不抛异常）。"""
    if not cookies:
        return ""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return ""

    pw_cookies = []
    for k, v in cookies.items():
        if not v:
            continue
        for dom in (".doubao.com", "www.doubao.com"):
            pw_cookies.append({
                "name": str(k), "value": str(v), "domain": dom, "path": "/",
                "httpOnly": False, "secure": True, "sameSite": "Lax",
            })

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                ctx = browser.new_context(
                    user_agent=UA, locale="zh-CN",
                    viewport={"width": 1280, "height": 800},
                )
                ctx.add_cookies(pw_cookies)
                page = ctx.new_page()
                # 必须先到 doubao.com 域下，fetch 才会带上 cookie（同源）
                page.goto("https://www.doubao.com/chat/",
                          wait_until="domcontentloaded", timeout=timeout_ms)
                raw = page.evaluate(
                    """async (url) => {
                        try {
                            const r = await fetch(url, { credentials: 'include' });
                            return { status: r.status, body: await r.text() };
                        } catch (e) {
                            return { status: -1, body: String(e) };
                        }
                    }""",
                    INFO_URL,
                )
                if not raw or raw.get("status") != 200:
                    return ""
                payload = json.loads(raw.get("body") or "{}")
                data = payload.get("data")
                if not isinstance(data, dict):
                    return ""
                # session 过期时 data.name == "session_expired"
                return _pick_name(data)
            finally:
                browser.close()
    except Exception:
        return ""


def fetch_nickname_by_session_file(session_file: str) -> str:
    """从 .doubao_session.json 读取 cookie 后取昵称。"""
    try:
        with open(session_file, encoding="utf-8") as f:
            d = json.load(f)
        cookies = d.get("cookies") or {}
        if not isinstance(cookies, dict):
            return ""
        return fetch_nickname(cookies)
    except Exception:
        return ""
