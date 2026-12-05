# -*- coding: utf-8 -*-
"""验证连线显示：① 库里有连线 ② 页面默认是否渲染出 .react-flow__edge
只读，不改任何数据。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"
c = httpx.Client(trust_env=False, timeout=30)

g = c.get(f"{BASE}/api/canvases/{CANVAS}/graph").json()
print(f"库里: 节点 {len(g['nodes'])}  连线 {len(g['edges'])}")

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
    pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(5.0)

    r = pg.evaluate("""()=>{
      const wrap=document.querySelector('.cvwrap') || document.querySelector('main')
                 || document.body.firstElementChild;
      const edges=document.querySelectorAll('.react-flow__edge');
      const hidden=document.querySelector('.edges-hidden');
      // 检查 wrapper 上有没有 edges-hidden
      let hiddenOn=null;
      if(wrap) hiddenOn=wrap.classList.contains('edges-hidden');
      const btn=[...document.querySelectorAll('button')]
        .find(b=>(b.title||'').includes('隐藏节点连线')||(b.title||'').includes('显示节点连线'));
      return {
        edgeEls: edges.length,
        edgesHiddenClass: !!hidden,
        wrapperCls: wrap? wrap.className.slice(0,60):null,
        hiddenOnWrapper: hiddenOn,
        btnTitle: btn? btn.title: null,
      };
    }""")
    print("页面:", r)

    pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_edges.png")

    # 点一下开关再看
    if r["btnTitle"]:
        pg.evaluate("""()=>{const b=[...document.querySelectorAll('button')]
          .find(x=>(x.title||'').includes('节点连线')); if(b) b.click();}""")
        time.sleep(1.2)
        r2 = pg.evaluate("()=>({edgeEls: document.querySelectorAll('.react-flow__edge').length,"
                         " hidden: !!document.querySelector('.edges-hidden')})")
        print("点一下后:", r2)
        pg.evaluate("""()=>{const b=[...document.querySelectorAll('button')]
          .find(x=>(x.title||'').includes('节点连线')); if(b) b.click();}""")
        time.sleep(1.2)
        r3 = pg.evaluate("()=>({edgeEls: document.querySelectorAll('.react-flow__edge').length,"
                         " hidden: !!document.querySelector('.edges-hidden')})")
        print("再点回来:", r3)
    b.close()
