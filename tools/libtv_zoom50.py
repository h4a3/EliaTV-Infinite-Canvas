import os
for k in ("http_proxy","https_proxy","HTTP_PROXY","HTTPS_PROXY","all_proxy","ALL_PROXY"):
    os.environ.pop(k, None)
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
from playwright.sync_api import sync_playwright

MEAS = r"""() => {
  const vpEl = document.querySelector('.react-flow__viewport')
  const zoom = vpEl ? +new DOMMatrixReadOnly(getComputedStyle(vpEl).transform).a.toFixed(4) : null
  const img = document.querySelector('.react-flow__node-image')
  const ib = img ? img.getBoundingClientRect() : null
  // 找「首帧」那个文字元素，量它的 CSS 字号 + 屏幕高度
  let titleInfo = null
  if (img) {
    for (const el of img.querySelectorAll('*')) {
      if (el.childElementCount) continue
      const t = (el.textContent || '').trim()
      if (t !== '首帧') continue
      const cs = getComputedStyle(el), r = el.getBoundingClientRect()
      titleInfo = { cssFont: cs.fontSize, screenH: Math.round(r.height), screenW: Math.round(r.width),
                    tf: (cs.transform||'none').slice(0,30) }
      break
    }
  }
  return { zoom,
           nodeScreen: ib ? [Math.round(ib.width), Math.round(ib.height)] : null,
           title: titleInfo }
}"""

with sync_playwright() as p:
    br = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ctx = br.contexts[0]
    pg = ctx.pages[0]
    print("初始:", pg.evaluate(MEAS))

    # 鼠标移到画布区域中间，滚轮缩小
    box = pg.evaluate("""() => { const el = document.querySelector('.react-flow')
        const r = el.getBoundingClientRect(); return [Math.round(r.left+r.width/2), Math.round(r.top+r.height/2)] }""")
    pg.mouse.move(box[0], box[1])
    for i in range(14):
        pg.mouse.wheel(0, 260); pg.wait_for_timeout(160)
        z = pg.evaluate("()=>{const v=document.querySelector('.react-flow__viewport');return +new DOMMatrixReadOnly(getComputedStyle(v).transform).a.toFixed(3)}")
        if z <= 0.52:
            break
    pg.wait_for_timeout(900)
    print("缩小后:", pg.evaluate(MEAS))
    pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tools/libtv_50_real.png")

    # 再放大一点确认是否精确 50%
    print("当前 zoom 文案:", pg.evaluate(r"""()=>[...document.querySelectorAll('body *')]
        .filter(e=>e.childElementCount===0 && /^\d{1,3}%$/.test((e.textContent||'').trim()))
        .map(e=>e.textContent.trim()).slice(0,4)"""))
    br.close()
