import os, json
for k in ("http_proxy","https_proxy","HTTP_PROXY","HTTPS_PROXY","all_proxy","ALL_PROXY"):
    os.environ.pop(k, None)
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
from playwright.sync_api import sync_playwright

URL = ("https://www.liblib.tv/canvas?spaceId=12476828"
       "&projectId=6e44b34837ca47ce985240be911ebd45")

MEAS = r"""() => {
  const vp = document.querySelector('.react-flow__viewport')
  const zoom = vp ? +new DOMMatrixReadOnly(getComputedStyle(vp).transform).a.toFixed(4) : null
  const img = document.querySelector('.react-flow__node-image')
  const ib = img ? img.getBoundingClientRect() : null

  const pick = (sel) => { const el = img?.querySelector(sel); if (!el) return null
    const r = el.getBoundingClientRect(); const cs = getComputedStyle(el)
    return { size: [Math.round(r.width), Math.round(r.height)], fs: cs.fontSize,
             cssSize: zoom ? [Math.round(r.width/zoom), Math.round(r.height/zoom)] : null } }

  // 「首帧」文字（参考图角标）
  let badge = null
  for (const el of (img?.querySelectorAll('*') || [])) {
    if (el.childElementCount) continue
    if ((el.textContent||'').trim() !== '首帧') continue
    const cs = getComputedStyle(el), r = el.getBoundingClientRect()
    badge = { fs: cs.fontSize, screen: [Math.round(r.width), Math.round(r.height)],
              cssFs: zoom ? +(parseFloat(cs.fontSize)).toFixed(2) : null }
    break
  }

  // 对话框/输入区：textarea 或 composer 类名
  const ta = img?.querySelector('textarea')
  const composer = img?.querySelector('[class*="composer"], [class*="Composer"], [class*="input-area"], [class*="prompt"]')

  return {
    zoom,
    node: ib ? { screen: [Math.round(ib.width), Math.round(ib.height)],
                 cssSize: [Math.round(ib.width/zoom), Math.round(ib.height/zoom)] } : null,
    badge,
    textarea: ta ? (() => { const r = ta.getBoundingClientRect(); const cs = getComputedStyle(ta)
      return { screen: [Math.round(r.width), Math.round(r.height)], fs: cs.fontSize,
               cssSize: [Math.round(r.width/zoom), Math.round(r.height/zoom)] } })() : null,
    composer: composer ? (() => { const r = composer.getBoundingClientRect()
      return { cls: (composer.className||'').toString().slice(0,40),
               screen: [Math.round(r.width), Math.round(r.height)],
               cssSize: [Math.round(r.width/zoom), Math.round(r.height/zoom)] } })() : null,
  }
}"""

def set_zoom(pg, label):
    # 点百分比按钮 → 点对应档位
    pos = pg.evaluate(r"""() => {
      const el = [...document.querySelectorAll('body *')]
        .find(e => e.childElementCount === 0 && /^\d{1,3}%$/.test((e.textContent||'').trim()))
      if (!el) return null
      const r = el.getBoundingClientRect()
      return [Math.round(r.left + r.width/2), Math.round(r.top + r.height/2)]
    }""")
    if not pos: return False
    pg.mouse.click(pos[0], pos[1]); pg.wait_for_timeout(1000)
    tgt = pg.evaluate(r"""(label) => {
      const el = [...document.querySelectorAll('body *')]
        .find(e => e.childElementCount === 0 && (e.textContent||'').trim() === label)
      if (!el) return null
      const r = el.getBoundingClientRect()
      return [Math.round(r.left + r.width/2), Math.round(r.top + r.height/2)]
    }""", label)
    if not tgt:
        pg.keyboard.press("Escape"); return False
    pg.mouse.click(tgt[0], tgt[1]); pg.wait_for_timeout(1800)
    return True

with sync_playwright() as p:
    br = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ctx = br.contexts[0]; pg = ctx.pages[0]
    pg.goto(URL, wait_until="domcontentloaded"); pg.wait_for_timeout(8000)

    for label in ("缩放至 100%", "缩放至 50%"):
        ok = set_zoom(pg, label)
        print(f"\n=== 点「{label}」: {ok} ===")
        print(json.dumps(pg.evaluate(MEAS), ensure_ascii=False, indent=1))
        pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tools/libtv_{label.replace('缩放至 ','').replace('%','')}.png")
    br.close()
