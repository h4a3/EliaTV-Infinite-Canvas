"""LibTV 缩放倍率测量（登录后运行）。

通过 CDP 接管 tools/libtv_session.py 打开的那个浏览器（已登录），
打开目标画布 → 读画布当前 zoom → 量节点/标题的真实屏幕尺寸 →
再把缩放调到 50% 复量一次 → 输出可以直接和我们对比的数字。
"""
import json, os, sys, time

for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
    os.environ.pop(k, None)
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from playwright.sync_api import sync_playwright

URL = ("https://www.liblib.tv/canvas?spaceId=12476828"
       "&projectId=6e44b34837ca47ce985240be911ebd45")

PROBE = r"""() => {
  const out = { nodes: [], zoomText: null, scaleCandidates: [], cssVars: {} }

  // 1) zoom 文案（工具栏上的 "50%" 之类）
  const txts = [...document.querySelectorAll('body *')]
    .filter(e => e.childElementCount === 0)
    .map(e => (e.textContent || '').trim())
    .filter(t => /^\d{1,3}%$/.test(t))
  out.zoomText = txts.slice(0, 6)

  // 2) 找"节点"元素：常见 class 关键词
  const SEL = ['.react-flow__node', '[class*="node"]', '[class*="Node"]', '[class*="card"]']
  const seen = new Set()
  for (const s of SEL) {
    for (const el of document.querySelectorAll(s)) {
      const r = el.getBoundingClientRect()
      if (r.width < 80 || r.height < 60) continue
      if (seen.has(el)) continue
      seen.add(el)
      out.nodes.push({
        cls: (el.className || '').toString().slice(0, 60),
        size: [Math.round(r.width), Math.round(r.height)],
        // transform 链上有 scale 的，说明是画布层
        tf: (getComputedStyle(el).transform || 'none').slice(0, 40),
      })
      if (out.nodes.length >= 12) break
    }
    if (out.nodes.length >= 12) break
  }

  // 3) 画布容器 / viewport 的 scale
  for (const el of document.querySelectorAll('*')) {
    const t = getComputedStyle(el).transform
    if (!t || t === 'none') continue
    const m = t.match(/matrix\(([-\d.]+)/)
    if (m) {
      const s = parseFloat(m[1])
      if (s > 0.05 && s < 5 && Math.abs(s - 1) > 0.01) {
        out.scaleCandidates.push({ cls: (el.className || '').toString().slice(0, 44), scale: +s.toFixed(3) })
      }
    }
    if (out.scaleCandidates.length >= 8) break
  }

  // 4) 页面根上可能定义的反向缩放变量
  const root = getComputedStyle(document.documentElement)
  for (const name of ['--cv-inv', '--zoom-inv', '--inv-scale', '--ui-scale', '--scale']) {
    const v = root.getPropertyValue(name).trim()
    if (v) out.cssVars[name] = v
  }
  return out
}"""


def probe(pg, label):
    data = pg.evaluate(PROBE)
    print(f"\n===== {label} =====")
    print("zoom 文案:", data["zoomText"])
    print("scale 候选:", data["scaleCandidates"][:5])
    print("css 变量:", data["cssVars"])
    print("节点（前 6 个）：")
    for n in data["nodes"][:6]:
        print(f"   {n['size']}  {n['cls']}")
    return data


def main():
    with sync_playwright() as p:
        br = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        ctx = br.contexts[0]
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        pg.goto(URL, wait_until="domcontentloaded")
        pg.wait_for_timeout(9000)

        body = pg.evaluate("()=> (document.body.innerText||'').slice(0,150).replace(/\\n+/g,' | ')")
        print("页面正文开头:", body)
        if "登录" in body and "画布" not in body:
            print("!! 看起来还没登录，先登录再跑这个脚本")
            return 1

        probe(pg, "当前缩放")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tools/libtv_now.png")

        # 尝试把缩放调到 50%：找缩放按钮 / 百分比文字点开菜单
        clicked = pg.evaluate(r"""() => {
          const el = [...document.querySelectorAll('body *')]
            .find(e => e.childElementCount === 0 && /^\d{1,3}%$/.test((e.textContent||'').trim()))
          if (!el) return false
          el.closest('button, [role=button], div')?.click()
          return true
        }""")
        pg.wait_for_timeout(1200)
        opt = pg.evaluate(r"""() => {
          const items = [...document.querySelectorAll('body *')].filter(e =>
            e.childElementCount === 0 && /^50%$/.test((e.textContent||'').trim()))
          if (!items.length) return null
          const r = items[0].getBoundingClientRect()
          return [Math.round(r.left + r.width/2), Math.round(r.top + r.height/2)]
        }""")
        print("点开缩放菜单:", clicked, " 50% 选项:", opt)
        if opt:
            pg.mouse.click(opt[0], opt[1])
            pg.wait_for_timeout(1800)
            probe(pg, "缩放到 50% 后")
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tools/libtv_50.png")
        br.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
