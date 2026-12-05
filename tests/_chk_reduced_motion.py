# -*- coding: utf-8 -*-
"""检测**本机系统**默认的 prefers-reduced-motion 偏好。

Playwright 不传 reduced_motion 时会跟随系统设置 → 直接读 matchMedia 即可。
"""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    pg = b.new_page()
    pg.goto("about:blank")
    r = pg.evaluate("""() => ({
        reduce: matchMedia('(prefers-reduced-motion: reduce)').matches,
        noPref: matchMedia('(prefers-reduced-motion: no-preference)').matches,
    })""")
    print("本机系统 prefers-reduced-motion:", r)
    print("→ 系统开了「减少动态效果」" if r["reduce"] else "→ 系统未开「减少动态效果」")
    b.close()
