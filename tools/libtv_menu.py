import os
for k in ("http_proxy","https_proxy","HTTP_PROXY","HTTPS_PROXY","all_proxy","ALL_PROXY"):
    os.environ.pop(k, None)
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
from playwright.sync_api import sync_playwright

URL = ("https://www.liblib.tv/canvas?spaceId=12476828"
       "&projectId=6e44b34837ca47ce985240be911ebd45")

with sync_playwright() as p:
    br = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ctx = br.contexts[0]
    pg = ctx.pages[0]
    pg.goto(URL, wait_until="domcontentloaded")
    pg.wait_for_timeout(8000)
    z = pg.evaluate("()=>{const v=document.querySelector('.react-flow__viewport');return v?+new DOMMatrixReadOnly(getComputedStyle(v).transform).a.toFixed(3):null}")
    print("恢复后 zoom =", z)

    # 点开缩放百分比
    ok = pg.evaluate(r"""() => {
      const el = [...document.querySelectorAll('body *')]
        .find(e => e.childElementCount === 0 && /^\d{1,3}%$/.test((e.textContent||'').trim()))
      if (!el) return null
      const r = el.getBoundingClientRect()
      return [Math.round(r.left + r.width/2), Math.round(r.top + r.height/2)]
    }""")
    print("百分比按钮位置:", ok)
    if ok:
        pg.mouse.click(ok[0], ok[1])
        pg.wait_for_timeout(1200)
        items = pg.evaluate(r"""() => [...document.querySelectorAll('body *')]
            .filter(e => e.childElementCount === 0)
            .map(e => (e.textContent||'').trim())
            .filter(t => t && t.length <= 12 && (/%$/.test(t) || /适合|缩放|放大|缩小|适应/.test(t)))
            .slice(0, 20)""")
        print("菜单项:", items)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tools/libtv_zoommenu.png")
    br.close()
