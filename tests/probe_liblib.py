# -*- coding: utf-8 -*-
"""用无头浏览器打开 LibTV 画布，观察它的连线/粒子效果。
不修改对方任何数据 —— 只加载、截图、读取 DOM 里的视觉参数。
"""
import time
from playwright.sync_api import sync_playwright

URL = ("https://www.liblib.tv/canvas?spaceId=11862380"
       "&projectId=d24b7cff64924730947c8f9f5ee7ea0f")
OUT = "E:/EliaTV-Infinite-Canvas/tests/_liblib"

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=2)
    try:
        pg.goto(URL, timeout=60000, wait_until="domcontentloaded")
        pg.wait_for_timeout(6000)
        print("标题:", pg.title()[:80])
        pg.screenshot(path=f"{OUT}_load.png")

        # 看看画布区域是否加载出来
        info = pg.evaluate("""()=>({
          svgCount: document.querySelectorAll('svg').length,
          canvasCount: document.querySelectorAll('canvas').length,
          hasText: document.body.innerText.slice(0,160).replace(/\\s+/g,' '),
        })""")
        print("页面信息:", info)

        # 读取连线相关的视觉参数（SVG path 的 stroke / dasharray）
        styles = pg.evaluate("""()=>{
          const out=[];
          document.querySelectorAll('svg path, svg polyline, path').forEach(p=>{
            const s=getComputedStyle(p);
            if(s.stroke && s.stroke!=='none'){
              out.push({stroke:s.stroke, sw:s.strokeWidth,
                        da:s.strokeDasharray, op:s.strokeOpacity,
                        w:p.getAttribute('width'), h:p.getAttribute('height')});
            }});
          return out.slice(0,20);}""")
        print("\n连线/路径样式:")
        for s in styles[:14]:
            print("  ", s)
        b.close()
    except Exception as e:
        print("出错:", type(e).__name__, str(e)[:200])
        pg.screenshot(path=f"{OUT}_err.png")
        b.close()
