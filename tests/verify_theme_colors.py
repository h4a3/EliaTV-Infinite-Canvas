# -*- coding: utf-8 -*-
"""实测：四个主题下，画布底色 / 卡片底色 / 文字色 的实际计算值。
用来判断「深底 + 白卡片」到底是主题设计的本来面目，还是变量没生效。"""
import time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "3bf22954646b"   # verify_node_layout.py 建的画布

JS = """() => {
  const cs = getComputedStyle(document.documentElement);
  const card = document.querySelector('.canvas-node');
  const flow = document.querySelector('.react-flow__pane')?.parentElement
            || document.querySelector('.react-flow');
  const title = document.querySelector('.node-title');
  const body = document.querySelector('.node-body');
  return {
    theme: document.documentElement.dataset.theme || '(none)',
    varApp: cs.getPropertyValue('--c-app').trim(),
    varNodeBg: cs.getPropertyValue('--c-node-bg').trim(),
    varCanvas: cs.getPropertyValue('--c-canvas').trim(),
    cardBg: card ? getComputedStyle(card).backgroundColor : null,
    cardBorder: card ? getComputedStyle(card).borderColor : null,
    flowBg: flow ? getComputedStyle(flow).backgroundColor : null,
    titleColor: title ? getComputedStyle(title).color : null,
    bodyColor: body ? getComputedStyle(body).color : null,
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 950})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=25000)
    time.sleep(2.5)

    for th in ["light", "dark", "libtv", "oii"]:
        pg.evaluate("t=>{localStorage.setItem('ic-theme',t);"
                    "document.documentElement.dataset.theme=t}", th)
        pg.evaluate("""() => {
          // resolveTheme 对 light/dark/system 有额外处理，这里直接写死变量作用域即可
        }""")
        pg.wait_for_timeout(350)
        r = pg.evaluate(JS)
        print(f"--- 设定 {th} ---")
        print(f"  data-theme 实际 = {r['theme']}")
        print(f"  --c-app={r['varApp']}  --c-node-bg={r['varNodeBg']}")
        print(f"  画布实际底色 = {r['flowBg']}")
        print(f"  卡片实际底色 = {r['cardBg']}   边框 = {r['cardBorder']}")
        print(f"  标题字色 = {r['titleColor']}")
        pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_th_{th}.png")

    b.close()
print("截图: tests/_th_light.png / _th_dark.png / _th_libtv.png / _th_oii.png")
