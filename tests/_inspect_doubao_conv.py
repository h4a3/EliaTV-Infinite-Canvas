# -*- coding: utf-8 -*-
"""Inspect Doubao conversation page for confirmation buttons/selectors."""
import json
import sys
from pathlib import Path

HUB_ROOT = Path(r"E:\doudoudoubao")
sys.path.insert(0, str(HUB_ROOT))
sys.path.insert(0, str(HUB_ROOT / "doubao2api"))

from playwright.sync_api import sync_playwright

session = json.load(open(HUB_ROOT / "accounts" / "acc04" / ".doubao_session.json", encoding="utf-8"))
cookies = session.get("cookies") or {}
pw_cookies = [
    {"name": str(k), "value": str(v), "domain": ".doubao.com", "path": "/"}
    for k, v in cookies.items() if k and v
]

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    if pw_cookies:
        context.add_cookies(pw_cookies)
    page = context.new_page()
    page.goto("https://www.doubao.com/chat/38439955888904962", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(8000)
    print("URL", page.url)
    body_text = page.locator("body").inner_text()
    print("BODY_TAIL:", body_text[-2000:])
    # print any elements with relevant text
    for text in ["开始生成", "确认生成", "确认", "生成视频"]:
        loc = page.get_by_text(text, exact=False)
        try:
            print("TEXT", text, "count", loc.count())
            if loc.count() > 0:
                for i in range(min(loc.count(), 5)):
                    print("  ", i, loc.nth(i).evaluate("el => el.tagName + '|' + (el.textContent||'').slice(0,100)"))
        except Exception as e:
            print("TEXT_ERR", text, e)
    # print data-plugin identifiers
    try:
        ids = page.eval_on_selector_all("[data-plugin-identifier]", "els => els.map(e => e.getAttribute('data-plugin-identifier'))")
        print("PLUGIN_IDS", ids[:30])
    except Exception as e:
        print("PLUGIN_ERR", e)
    browser.close()
