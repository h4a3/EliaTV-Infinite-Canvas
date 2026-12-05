# -*- coding: utf-8 -*-
import time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_sk","ratio":"16:9"}).json(); cid=cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={"nodes":[],"edges":[],
  "viewport":{"x":560,"y":450,"zoom":0.85},"baseRevision":0}).raise_for_status()
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1400,"height":900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".react-flow",timeout=30000); time.sleep(4.0)
        pg.locator("[title='打开 AI 对话栏']").first.click(); time.sleep(1.5)
        pg.evaluate("""()=>{window.__tr=[];const t0=performance.now();
          const t=setInterval(()=>{const el=document.querySelector('.mp-panel');
            if(!el)return;
            window.__tr.push({ms:Math.round(performance.now()-t0),off:el.offsetHeight,
              top:el.offsetTop, items:document.querySelectorAll('.sk-item').length,
              secs:document.querySelectorAll('.mp-sec').length,
              empty:document.querySelectorAll('.mp-empty').length,
              styleMax:el.style.maxHeight});},8);
          setTimeout(()=>clearTimeout(t),1000);}""")
        pg.locator("[title*='选择 Skill']").first.click(); time.sleep(1.3)
        tr=pg.evaluate("()=>window.__tr"); prev=None
        for x in tr:
            k=(x['off'],x['top'],x['items'],x['secs'],x['empty'])
            if k!=prev:
                print(f"  {x['ms']:>4}ms off={x['off']} top={x['top']} skill项={x['items']} 分区={x['secs']} 空态={x['empty']} maxH={x['styleMax']}")
                prev=k
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
