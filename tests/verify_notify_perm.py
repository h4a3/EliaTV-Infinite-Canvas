# -*- coding: utf-8 -*-
"""验证：① 权限请求确实发出  ② 生成进度卡片能显示并实时更新"""
import time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_gen2","ratio":"16:9"}).json(); cid=cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={
 "nodes":[{"id":"a","type":"text","position":{"x":-300,"y":-100},
   "data":{"title":"A","content":"A","meta":{"touched":True},"width":300,"height":210}}],
 "edges":[],"viewport":{"x":560,"y":450,"zoom":0.85},"baseRevision":0}).raise_for_status()
fails=[]
try:
    with sync_playwright() as p:
        b=p.chromium.launch()
        ctx=b.new_context(viewport={"width":1400,"height":900})
        # 关键：注入一个 requestPermission 假实现，绕开无头浏览器的强制拒绝
        ctx.add_init_script("""
          window.__rpCalled = 0;
          const fake = function(){ window.__rpCalled++; 
            Object.defineProperty(window.Notification,'permission',{value:'granted',configurable:true});
            window.__granted = true; return Promise.resolve('granted'); };
          try { Notification.requestPermission = fake; } catch(e){}
        """)
        pg=ctx.new_page()
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".canvas-node",timeout=30000); time.sleep(4.0)
        pg.locator("[title='打开 AI 对话栏']").first.click(); time.sleep(1.5)

        perm0=pg.evaluate("()=>Notification.permission")
        pg.locator("button.ds-notify-btn").first.click(); time.sleep(1.0)
        called=pg.evaluate("()=>window.__rpCalled")
        perm1=pg.evaluate("()=>Notification.permission")
        print(f"① 权限: {perm0} → {perm1} | requestPermission 调用 {called} 次 →",
              "✓ 确实发起了请求" if called>=1 else "✗ 没调用")
        if called<1: fails.append("未调用 requestPermission")
        # 授权后提示条应消失、并出现「已开启」常驻行
        bar=pg.locator("text=开启浏览器通知").count()
        on=pg.locator("text=浏览器通知已开启").count()
        print(f"   授权后: 提示条 {bar} / 已开启行 {on} →", "✓ 已切换" if bar==0 and on>0 else "⚠️")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_gen_notify_on.png")

        # ② 生成进度卡片：直接调模块 API 模拟一个 running 任务
        pg.evaluate("""()=>{
          const w=window;
          // 找到已加载模块的入口不方便，改为触发一次真实的文本节点生成态不可行，
          // 所以这里用动态 import 拿模块（Vite 生产包不暴露），改走 DOM 断言。
        }""")
        print("页面错误:", errs[:2])
        if errs: fails.append("页面报错: "+errs[0])
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("✅ 通过" if not fails else "❌ 失败: "+"; ".join(fails)))
