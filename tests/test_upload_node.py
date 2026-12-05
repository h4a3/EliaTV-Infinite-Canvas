# -*- coding: utf-8 -*-
"""临时测试：右键上传图片后，新节点应为默认未选中状态（无边框/操作栏）。"""
from playwright.sync_api import sync_playwright

CANVAS = "68462294f4fe"
URL = f"http://127.0.0.1:8100/#/c/{CANVAS}"
TEST_IMG = r"E:\EliaTV-Infinite-Canvas\data\files\ee50fc270f86.png"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.goto(URL, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)

    # 先点击空白处，确保没有任何节点被选中
    page.mouse.click(900, 500)
    page.wait_for_timeout(300)

    before = page.locator('div.canvas-node').count()
    print("nodes before:", before)

    # 右键空白处打开菜单
    page.mouse.click(700, 400, button="right")
    page.wait_for_timeout(500)
    print("upload btn count:", page.locator('text=上传').count())

    # 点击“上传”，处理文件选择
    with page.expect_file_chooser() as fc_info:
        page.locator('text=上传').first.click()
    fc = fc_info.value
    fc.set_files(TEST_IMG)
    page.wait_for_timeout(1500)

    after = page.locator('div.canvas-node').count()
    print("nodes after:", after)

    # 检查是否有可见的 node-header（操作栏）
    visible_headers = page.locator('div.node-header:visible').count()
    print("visible headers:", visible_headers)

    # 检查新节点是否带选中边框样式（通过 header 可见性判断）
    if after > before and visible_headers == 0:
        print("RESULT: OK")
    else:
        print("RESULT: FAIL")
        browser.close()
        raise SystemExit(1)

    browser.close()
