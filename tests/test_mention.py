# -*- coding: utf-8 -*-
"""临时测试：视频节点提示词输入 @ 是否弹出图片选择并插入 @图片1。"""
from playwright.sync_api import sync_playwright

CANVAS = "68462294f4fe"
URL = f"http://127.0.0.1:8100/#/c/{CANVAS}"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.goto(URL, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)

    video_node = page.locator('div.canvas-node:has-text("视频")').first
    print("video_node count:", video_node.count())
    if video_node.count() == 0:
        print("RESULT: NO_VIDEO_NODE")
        browser.close()
        raise SystemExit(1)

    gen_btn = video_node.locator('button').first
    print("gen_btn count:", gen_btn.count())
    gen_btn.click()
    page.wait_for_timeout(600)

    ta = video_node.locator("textarea").first
    print("textarea count:", ta.count())
    print("has 参考图:", page.locator("text=参考图").count())
    ta.click()
    ta.press("@")
    page.wait_for_timeout(600)
    print("textarea value after @:", repr(ta.input_value()))
    print("has 参考图 after:", page.locator("text=参考图").count())

    popup = page.locator("text=选择要引用的图片")
    print("popup count:", popup.count())
    if popup.count() == 0:
        print("RESULT: POPUP_NOT_SHOWN")
        browser.close()
        raise SystemExit(2)

    first_img = page.locator('button:has-text("图片1")').first
    print("img1 button count:", first_img.count())
    first_img.dispatch_event("mousedown")
    page.wait_for_timeout(400)
    val = ta.input_value()
    print("popup after click:", page.locator("text=选择要引用的图片").count())
    print("textarea value:", repr(val))
    if "@图片1" in val:
        print("RESULT: OK")
    else:
        print("RESULT: INSERT_FAILED")
        browser.close()
        raise SystemExit(3)

    browser.close()
