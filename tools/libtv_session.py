"""启动一个**可见**的 Chrome 窗口并挂上 CDP 调试端口，等用户登录 LibTV。
登录完成后，另一个脚本通过 connect_over_cdp('http://127.0.0.1:9222') 接管测量。
"""
import sys, time
from playwright.sync_api import sync_playwright

URL = "https://www.liblib.tv/canvas?spaceId=12476828&projectId=6e44b34837ca47ce985240be911ebd45"
HOLD_SECONDS = 1800

with sync_playwright() as p:
    br = p.chromium.launch(
        headless=False,
        args=["--remote-debugging-port=9222", "--start-maximized"],
    )
    ctx = br.new_context(viewport=None)
    pg = ctx.new_page()
    pg.goto(URL, wait_until="domcontentloaded")
    print("READY 浏览器已打开，请在窗口里登录 LibTV", flush=True)
    for i in range(HOLD_SECONDS):
        time.sleep(1)
        if i % 60 == 0:
            print(f"alive {i}s url={pg.url[:80]}", flush=True)
    br.close()
