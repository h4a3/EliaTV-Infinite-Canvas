# -*- coding: utf-8 -*-
"""端到端验证：图片节点点生成 → AI 对话栏出现实时进度卡片 → 完成后变「完成」
   用路由 mock 拦截生成 API，模拟一个慢任务。"""
import time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_gen3","ratio":"16:9"}).json(); cid=cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={
 "nodes":[{"id":"a","type":"image","position":{"x":-320,"y":-160},
   "data":{"title":"测试图","content":"一只在雨中的橘猫","meta":{"touched":True},"width":320,"height":320}}],
 "edges":[],"viewport":{"x":600,"y":420,"zoom":0.9},"baseRevision":0}).raise_for_status()
fails=[]
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1400,"height":900})
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
        # mock 生成 API：先返回任务 id，任务查询返回 running→done
        state={"n":0}
        def on_req(r):
            u=r.request.url
            if "/api/generate/image" in u:
                state["n"]+=1
                r.fulfill(status=200, content_type="application/json",
                    body='{"task_id":"t_mock_1","id":"t_mock_1","status":"running"}')
            elif "/api/tasks/t_mock_1" in u:
                # 前 4 次 running，第 5 次 done
                state["n"]+=1
                if state["n"] > 3:
                    r.fulfill(status=200, content_type="application/json",
                        body='{"status":"done","result":{"file_id":"f_demo"}}')
                else:
                    r.fulfill(status=200, content_type="application/json",
                        body='{"status":"running"}')
            else: r.continue_()
        pg.route("**/api/**", on_req)
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".canvas-node",timeout=30000); time.sleep(4.0)
        pg.locator("[title='打开 AI 对话栏']").first.click(); time.sleep(1.5)

        def cards():
            return pg.evaluate("""()=>[...document.querySelectorAll('div')]
              .filter(d=>d.textContent&&/图片生成/.test(d.textContent)&&d.className.includes('rounded-xl'))
              .map(d=>d.textContent.replace(/\\s+/g,' ').trim()).slice(0,3)""")

        print("初始卡片:",cards())
        # 点生成
        nb=pg.evaluate("()=>{const n=document.querySelector('.canvas-node').getBoundingClientRect();return [Math.round(n.x+n.width/2),Math.round(n.y+n.height/2)];}")
        pg.mouse.click(nb[0],nb[1]); time.sleep(1.2)
        btn=pg.locator("[title*='生成图片']")
        print("生成按钮数:",btn.count())
        if btn.count()==0: fails.append("找不到生成按钮")
        else:
            btn.first.click()
            # 采样进度
            seen=[]
            for i in range(24):
                time.sleep(0.8)
                c0=cards()
                seen.append(c0[0][:40] if c0 else "(无)")
            print("① 进度采样:")
            for i,s in enumerate(seen): print(f"   {i}: {s}")
            got_running=any("生成" in s and "%" in s for s in seen)
            got_done=any("完成" in s for s in seen)
            print(f"② 出现百分比={got_running} 出现完成={got_done} →",
                  "✓" if got_running and got_done else "✗")
            if not got_running: fails.append("进度百分比未出现")
            if not got_done: fails.append("完成态未出现")
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_gen_progress.png")
        print("页面错误:",errs[:2])
        if errs: fails.append("报错: "+errs[0])
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("✅ 通过" if not fails else "❌ 失败: "+"; ".join(fails)))
