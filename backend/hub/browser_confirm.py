# -*- coding: utf-8 -*-
"""Playwright 兜底：在豆包网页上自动点击「确认生成」。

只在后台无浏览器重放失败后调用；用账号专属持久化浏览器目录，
页内请求由豆包自己的 JS 注入 a_bogus 签名，成功率最高。
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Dict, Optional

# ⚠️ 正在打开窗口的会话 id（用户 2026-10-18：「浏览器在不断创建 about:blank」）。
# 每个 `open_manual_confirm_in_browser` 调用都会 `launch_persistent_context` 起
# **一整个浏览器实例**（含 profile 锁），反复调就会堆进程 + 刷出一堆 about:blank。
# ✅ 同一会话只开一个窗口；窗口关闭（用户关掉或超时）后从集合移除，之后还能再开。
# ⚠️ 值是**打开时刻**（monotonic 秒）：超过 _OPEN_TTL 视为过期，
#    允许重新打开 —— 避免用户上一次点了、窗口已被手动关掉、
#    却因为集合没清而再也打不开。
_OPEN_CONVERSATIONS: Dict[str, float] = {}
_OPEN_LOCK = threading.Lock()
_OPEN_TTL = 180.0          # 秒；比默认等待时间略短


def open_manual_confirm_in_browser(
    cookies: Dict[str, str],
    conversation_id: str,
    user_data_dir=None,
    timeout_seconds: int = 180,
) -> None:
    """打开豆包会话窗口，让用户自己输入“确认 / 开始生成”。

    不做自动点击，也不做 API 自动确认；窗口会保留给用户操作，
    超时或用户关闭窗口后自动结束。
    """
    from playwright.sync_api import sync_playwright

    # ⚠️⚠️ **同一个会话已经在窗口里打开过就别再开**（用户 2026-10-18 实测报障：
    #   「浏览器在不断创建 about:blank」，实测进程里堆了 **29 个 chrome**）。
    #   起因：用户可能反复点按钮 / 多个任务等同一个会话确认，
    #   每点一次就 `launch_persistent_context` 起一个完整浏览器实例
    #   —— `new_page()` 到 `goto` 完成之间显示的就是 about:blank，
    #   那段空白期用户看得见 → 像被莫名刷了一堆空窗口。
    # ✅ 用一个**进程内集合**记住所「正在打开的会话」，重复的直接跳过。
    import time as _time
    with _OPEN_LOCK:
        now = _time.monotonic()
        prev = _OPEN_CONVERSATIONS.get(str(conversation_id))
        if prev is not None and (now - prev) < _OPEN_TTL:
            return                      # 刚开过，别重复开
        _OPEN_CONVERSATIONS[str(conversation_id)] = now

    profile = str(user_data_dir) if user_data_dir else None
    if profile:
        Path(profile).mkdir(parents=True, exist_ok=True)

    pw_cookies = [
        {"name": str(k), "value": str(v), "domain": ".doubao.com", "path": "/"}
        for k, v in (cookies or {}).items()
        if k and v
    ]

    with sync_playwright() as p:
        if profile:
            context = p.chromium.launch_persistent_context(
                profile,
                # ⚠️ True = 静默后台（用户 2026-10-18 要求）；别改回 False
                headless=True,
                viewport={"width": 1100, "height": 760},
                args=[
                    "--window-size=1200,800",
                    "--disable-blink-features=AutomationControlled",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
            )
        else:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1200, "height": 800})

        try:
            if pw_cookies:
                context.add_cookies(pw_cookies)
            page = context.pages[0] if context.pages else context.new_page()
            # ⚠️⚠️ **静默打开，不要抢焦点**（用户 2026-10-18 实测报障：
            #   「浏览器在不断创建 about:blank……需要制作成静默」）。
            #   之前是 `headless=False` + `bring_to_front()` → 每次都弹窗 + 抢焦点，
            #   用户正在做的别的事被反复打断。
            # ✅ 改成 **headless=True**：后台加载好会话页，用户随时点按钮/自己去窗口看，
            #    整个过程**不弹窗、不抢焦点、不显示 about:blank**。
            #    （`--headless=new` 仍在后台保留完整渲染能力，登录态/页面都正常。）
            page.goto(
                f"https://www.doubao.com/chat/{conversation_id}",
                wait_until="domcontentloaded",
                timeout=60000,
            )
            # ❌ 不再 bring_to_front() —— 那正是"弹出来抢焦点"的元凶
            page.wait_for_timeout(timeout_seconds * 1000)
        except Exception:
            # 用户提前关闭窗口等场景视为正常结束
            pass
        finally:
            # ⚠️ 窗口结束（用户关掉 / 超时 / 出错）必须**从集合里移除**，
            #   否则那个会话再也打不开了（去重集合没有过期机制）。
            with _OPEN_LOCK:
                _OPEN_CONVERSATIONS.pop(str(conversation_id), None)
            try:
                context.close()
            except Exception:
                pass
            try:
                pw.stop()
            except Exception:
                pass


def click_confirm_in_browser(
    cookies: Dict[str, str],
    conversation_id: str,
    user_data_dir=None,
    timeout_seconds: int = 120,
) -> bool:
    from playwright.sync_api import sync_playwright

    profile = str(user_data_dir) if user_data_dir else None
    if profile:
        Path(profile).mkdir(parents=True, exist_ok=True)

    pw_cookies = [
        {"name": str(k), "value": str(v), "domain": ".doubao.com", "path": "/"}
        for k, v in (cookies or {}).items()
        if k and v
    ]

    with sync_playwright() as p:
        if profile:
            context = p.chromium.launch_persistent_context(
                profile,
                # ⚠️ True = 静默后台（用户 2026-10-18 要求）；别改回 False
                headless=True,
                viewport={"width": 940, "height": 650},
                args=[
                    "--window-size=1000,720",
                    "--window-position=-2000,-2000",
                    "--disable-blink-features=AutomationControlled",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
            )
        else:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800})

        try:
            if pw_cookies:
                context.add_cookies(pw_cookies)
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(
                f"https://www.doubao.com/chat/{conversation_id}",
                wait_until="domcontentloaded",
                timeout=60000,
            )
            try:
                page.wait_for_selector(
                    '[data-plugin-identifier*="auth_confirm"]',
                    timeout=60000,
                )
            except Exception:
                # 部分新版只显示纯文字“回复 开始生成”，没有按钮容器时也尝试点文字
                pass

            # 等风控 SDK / msToken 初始化完成，避免 710022002
            page.wait_for_timeout(15000)

            # 豆包新版确认按钮文案可能是“确认生成 / 开始生成 / 确认并生成”。
            # 这里按真人点击的方式，优先点按钮容器内的可点击文字。
            clicked = False
            for text in ("开始生成", "确认生成", "确认并生成", "确认"):
                try:
                    loc = page.get_by_text(text, exact=True).last
                    if loc.count() > 0 and loc.is_visible():
                        loc.click(timeout=5000)
                        clicked = True
                        break
                except Exception:
                    continue
            if not clicked:
                # 兜底：直接在授权确认容器内找 button
                try:
                    page.locator(
                        '[data-plugin-identifier*="auth_confirm"] button'
                    ).last.click(timeout=5000)
                    clicked = True
                except Exception:
                    return False
            page.wait_for_timeout(8000)
            return True
        except Exception:
            return False
        finally:
            try:
                context.close()
            except Exception:
                pass
