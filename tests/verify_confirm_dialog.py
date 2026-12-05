# -*- coding: utf-8 -*-
"""验证删除项目弹窗（用户 2026-10-18：不要浏览器原生 confirm）"""
import time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
# 造一个临时画布当"项目"
cv=c.post(BASE+"/api/canvases",json={"name":"__待删除项目__","ratio":"16:9"}).json(); cid=cv["id"]
fails=[]
def chk(n,ok,d=""):
    print(f"  {n} →","✓" if ok else f"✗ {d}")
    if not ok: fails.append(n)
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1400,"height":900},
                                            device_scale_factor=2)
        # ⚠️ 监听原生 dialog：一旦弹出就说明还在用原生 confirm
        native=[]
        pg.on("dialog", lambda d: (native.append(d.message), d.dismiss()))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/"); time.sleep(3.0)

        # 点目标项目的删除按钮
        card=pg.locator("text=__待删除项目__").first
        chk("① 目标项目可见", card.count()>0)
        del_btn=pg.evaluate("""()=>{const el=[...document.querySelectorAll('*')]
            .find(e=>e.children.length===0 && e.textContent.trim()==='__待删除项目__');
          if(!el) return null;
          let n=el; for(let i=0;i<6&&n;i++){ n=n.parentElement; if(!n) break;
            const b=n.querySelector('button[title*="删除"],button[aria-label*="删除"]');
            if(b){ const r=b.getBoundingClientRect(); return [Math.round(r.x+r.width/2),Math.round(r.y+r.height/2)]; } }
          return null;}""")
        if not del_btn:
            print("  未找到删除按钮，改用 DOM 触发")
            pg.evaluate("""()=>{const el=[...document.querySelectorAll('*')]
              .find(e=>e.children.length===0 && e.textContent.trim()==='__待删除项目__');
              let n=el; for(let i=0;i<6&&n;i++){ n=n.parentElement; if(!n) break;
                const b=n.querySelector('button[title*="删除"],button[aria-label*="删除"]');
                if(b){ b.click(); return; } }}""")
        else:
            pg.mouse.click(del_btn[0], del_btn[1])
        time.sleep(1.2)

        # ① 不弹原生 confirm
        chk("① 未弹浏览器原生 confirm", len(native)==0, f"弹了: {native}")

        # ② 自定义弹窗出现
        vis=pg.locator(".cd-card").count()>0
        chk("② 自定义弹窗出现", vis)
        if vis:
            t=pg.locator(".cd-title").inner_text()
            m=pg.locator(".cd-msg").inner_text()
            print(f"     标题: {t}")
            print(f"     正文: {m}")
            chk("② 标题为「删除项目」", t=='删除项目', t)
            chk("② 正文含项目名", '__待删除项目__' in m, m)
            # 按钮顺序：取消在左、确认在右
            btns=pg.evaluate("()=>[...document.querySelectorAll('.cd-btn')].map(b=>b.textContent.trim())")
            print("     按钮:",btns)
            chk("② 按钮为 取消/确认", btns==['取消','确认'], str(btns))
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_confirm_dialog.png")

            # ③ 点「取消」→ 弹窗关闭、项目还在
            pg.locator(".cd-btn").first.click(); time.sleep(0.8)
            chk("③ 取消后弹窗关闭", pg.locator(".cd-card").count()==0)
            alive=pg.evaluate("()=>document.body.innerText.includes('__待删除项目__')")
            chk("③ 取消后项目未被删除", alive)

            # ④ 重新打开 → 点「确认」→ 真删
            pg.evaluate("""()=>{const el=[...document.querySelectorAll('*')]
              .find(e=>e.children.length===0 && e.textContent.trim()==='__待删除项目__');
              let n=el; for(let i=0;i<6&&n;i++){ n=n.parentElement; if(!n) break;
                const b=n.querySelector('button[title*="删除"],button[aria-label*="删除"]');
                if(b){ b.click(); return; } }}""")
            time.sleep(1.0)
            pg.locator(".cd-btn-primary").click(); time.sleep(1.8)
            gone=not pg.evaluate("()=>document.body.innerText.includes('__待删除项目__')")
            chk("④ 确认后项目被删除", gone)
            # 后端也确认删掉了
            left=pg.evaluate("()=>false")
            names=[x['name'] for x in c.get(BASE+'/api/canvases').json()['canvases']]
            chk("④ 后端已删除", '__待删除项目__' not in names, str(names[:3]))

        print("原生 dialog:",native)
        b.close()
finally:
    try: c.delete(f"{BASE}/api/canvases/{cid}")
    except: pass
print("\n"+("✅ 全部通过" if not fails else "❌ 失败: "+"; ".join(fails)))
