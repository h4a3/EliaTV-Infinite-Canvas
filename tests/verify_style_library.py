# -*- coding: utf-8 -*-
"""验证风格库：handraw 新国风卡片是否正常显示（封面/中文名/商用角标）。"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
OUT = "E:/EliaTV-Infinite-Canvas/tests/_styles"

c = httpx.Client(trust_env=False, timeout=60)
cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_style", "ratio": "16:9"}).json()
CID = cv["id"]

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".react-flow", timeout=30000); time.sleep(3.0)

        # 打开素材库 dock → 风格库
        pg.evaluate("""()=>{const b=[...document.querySelectorAll('button')]
          .find(x=>(x.title||'').includes('素材库：'));
          if(b) b.click();}""")
        time.sleep(2.5)
        pg.evaluate("""()=>{const t=[...document.querySelectorAll('button,div,span')]
          .filter(x=>(x.textContent||'').trim()==='风格库');
          if(t[0]) t[0].click();}""")
        time.sleep(2.5)
        print("风格广场已开:", pg.evaluate("()=>!!document.body.innerText.match(/风格广场/)"))

        # 切到「新国风」分类
        pg.evaluate("""()=>{const c=[...document.querySelectorAll('button,span,div')]
          .find(x=>(x.textContent||'').trim()==='新国风');
          if(c) c.click();}""")
        time.sleep(2.0)

        r = pg.evaluate("""()=>{
          const imgs=[...document.querySelectorAll('img')].filter(i=>
            (i.src||'').includes('style-covers-handraw'));
          const txt=document.body.innerText;
          return {
            handrawImgs: imgs.length,
            brokenImgs: imgs.filter(i=>i.complete && i.naturalWidth===0).length,
            hasCommercialBadge: txt.includes('商用'),
            hasCnName: /温柔自然梦绘|黑白极简冷幽默|修长新中式/.test(txt),
            hasEnName: txt.includes('Gentle Nature Dreambook'),
            firstImg: imgs[0] ? [imgs[0].naturalWidth, imgs[0].naturalHeight] : null,
          };
        }""")
        print("检查:", r)
        pg.screenshot(path=f"{OUT}_xinguofeng.png")

        # 打开一个详情看许可信息
        pg.evaluate("""()=>{const i=document.querySelector('img[src*="style-covers-handraw"]');
          if(i){const b=i.closest('button')||i.closest('div'); b&&b.click();}}""")
        time.sleep(2.0)
        d = pg.evaluate("""()=>{const t=document.body.innerText;
          return {hasLicense: /MIT/.test(t), hasSource: /yang0\\/handraw-style/.test(t),
                  hasCommercial: t.includes('可商用')};}""")
        print("详情:", d)
        pg.screenshot(path=f"{OUT}_detail.png")
        b.close()
finally:
    c.delete(BASE + f"/api/canvases/{CID}")
    print("临时画布已删除")
