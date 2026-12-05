import os
for k in ("http_proxy","https_proxy","HTTP_PROXY","HTTPS_PROXY","all_proxy","ALL_PROXY"):
    os.environ.pop(k, None)
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
from playwright.sync_api import sync_playwright

PROBE = r"""() => {
  const vpEl = document.querySelector('.react-flow__viewport')
  const vm = vpEl ? new DOMMatrixReadOnly(getComputedStyle(vpEl).transform) : null
  const zoom = vm ? +vm.a.toFixed(4) : null

  const img = document.querySelector('.react-flow__node-image')
  const shell = img ? (img.querySelector('[class*="node"]') || img.firstElementChild) : null
  const ib = img ? img.getBoundingClientRect() : null
  const sb = shell ? shell.getBoundingClientRect() : null

  // 找节点内的"标题"：文字短、字号非 0
  const texts = []
  if (img) {
    for (const el of img.querySelectorAll('*')) {
      if (el.childElementCount) continue
      const t = (el.textContent || '').trim()
      if (!t || t.length > 14) continue
      const cs = getComputedStyle(el)
      const r = el.getBoundingClientRect()
      if (r.width < 4 || r.height < 4) continue
      texts.push({ t, fs: cs.fontSize, rectH: Math.round(r.height), cls: (el.className||'').toString().slice(0,30) })
      if (texts.length >= 8) break
    }
  }
  return {
    zoom,
    nodeScreen: ib ? [Math.round(ib.width), Math.round(ib.height)] : null,
    shellScreen: sb ? [Math.round(sb.width), Math.round(sb.height)] : null,
    nodeCss: ib && zoom ? [Math.round(ib.width / zoom), Math.round(ib.height / zoom)] : null,
    texts,
    html: img ? img.outerHTML.slice(0, 700) : null,
  }
}"""

with sync_playwright() as p:
    br = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ctx = br.contexts[0]
    pg = ctx.pages[0]
    r = pg.evaluate(PROBE)
    print("zoom =", r["zoom"])
    print("节点屏幕 =", r["nodeScreen"], " 换算 100% =", r["nodeCss"])
    print("内部文字:")
    for t in r["texts"]:
        print("   ", t)
    print("\n节点 HTML 片段:\n", (r["html"] or "")[:500])
    br.close()
