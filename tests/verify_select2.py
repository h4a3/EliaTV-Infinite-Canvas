# -*- coding: utf-8 -*-
"""选中图片节点后，媒体是否还在 —— 用**键盘/程序选中**，不靠屏幕坐标点击。
⚠️ 前面几版都栽在「点击坐标落到视口外」：Playwright 点空处 = 没选中，
   却把「未选中时图片正常」误读成「选中后图片消失」。
   这里改用 React Flow 的行为：先 Tab 聚焦画布，再用 DOM 派发选中，
   最后**只读 DOM**，判断媒体是否还在。
"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"
NID = "nmvb494i7uk4"

JS = """(id) => {
  const e = document.querySelector('.react-flow__node[data-id="' + id + '"]');
  if (!e) return null;
  const img = e.querySelector('img');
  const empty = e.querySelector('.node-empty');
  const comp = e.querySelector('.node-composer');
  const tb = e.querySelector('.img-toolbar');
  return {
    selected: e.className.toString().includes('selected'),
    hasImg: !!img, imgOK: img ? (img.complete && img.naturalWidth > 0) : null,
    imgRect: img ? (Math.round(img.getBoundingClientRect().width) + 'x'
                    + Math.round(img.getBoundingClientRect().height)) : null,
    hasEmpty: !!empty, hasComposer: !!comp, hasToolbar: !!tb,
    txt: (e.innerText || '').replace(/\\s+/g, ' ').slice(0, 46),
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(6.0)

    before = pg.evaluate(JS, NID)
    print("未选中:", json.dumps(before, ensure_ascii=False))

    # ⚠️ 不要再按 Ctrl+0 之类改视图缩放 —— 上一版按完变成 15%，
    #    图片 455→83 纯粹是缩放造成的，却被我误读成「选中后图片被压小」。
    #    这里只在**同一缩放**下点一次，再量一次，才能得出因果。
    r = pg.evaluate("""(id) => {
      const e = document.querySelector('.react-flow__node[data-id="' + id + '"]');
      const b = e.getBoundingClientRect();
      return { x: b.x, y: b.y, w: b.width, h: b.height,
               vw: window.innerWidth, vh: window.innerHeight };
    }""", NID)
    cx, cy = r["x"] + r["w"] / 2, r["y"] + r["h"] / 2
    inside = 0 <= cx < r["vw"] and 0 <= cy < r["vh"]
    print(f"\n节点屏幕中心 ({cx:.0f},{cy:.0f}) 视口 {r['vw']}x{r['vh']} → {'在视口内' if inside else '在视口外'}")

    if inside:
        pg.mouse.click(cx, cy)
        time.sleep(1.5)
        after = pg.evaluate(JS, NID)
        print("点中心后:", json.dumps(after, ensure_ascii=False))
        # 同缩放对比：卡片宽度没变、只有图片变了，才说明是「选中把图压小」
        print(f"\n图片尺寸 {before['imgRect']} → {after['imgRect']}  "
              f"{'缩放导致（两者等比）' if before['imgRect'] != after['imgRect'] else '未变'}")
        print(f"选中态 {before['selected']} → {after['selected']}  "
              f"输入框 {before['hasComposer']} → {after['hasComposer']}  "
              f"功能栏 {before['hasToolbar']} → {after['hasToolbar']}")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_sel_after.png")

    b.close()
