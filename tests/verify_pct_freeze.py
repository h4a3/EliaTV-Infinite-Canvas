# -*- coding: utf-8 -*-
"""验证：等确认时进度条**冻结**、用户确认后**继续涨**（用户 2026-10-18）

场景：
  1. hub 任务 message = 「⏸ 等你确认…」→ needsConfirm=true → 进度冻结
  2. hub 任务 message 变成「已等待 N 秒」（用户已确认）→ needsConfirm=false → 进度继续
  3. 冻结期间进度**不动**；解冻后从冻结值继续（不重头、不跳变）
"""
import sys, time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_frz","ratio":"16:9"}).json(); cid=cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={
 "nodes":[{"id":"v1","type":"video","position":{"x":-320,"y":-200},
   "data":{"title":"冻结测试","content":"港口夕阳","meta":{"touched":True},"width":320,"height":320}}],
 "edges":[],"viewport":{"x":600,"y":420,"zoom":0.9},"baseRevision":0}).raise_for_status()
fails=[]
def chk(n,ok,d=""):
    print(f"  {n} →","✓" if ok else f"✗ {d}")
    if not ok: fails.append(n)

CONFIRM_MSG="⏸ 等你确认：豆包要求先确认参数才能开始生成。请点节点上的「打开豆包网页端」，在页面里回复「确认」或「开始生成」"
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1400,"height":900})
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
        # 用一个「可变」的 hub message：先等确认，后变成已等待
        state={"msg":CONFIRM_MSG}
        pg.route("**/api/hub/task/*", lambda r: r.fulfill(status=200,content_type="application/json",
            body='{"ok":true,"task":{"id":"hub_t1","account_id":"acc01",'
                 '"message":"'+state["msg"]+'"}}'))
        pg.route("**/api/tasks*", lambda r: r.fulfill(status=200,content_type="application/json",
            body='{"tasks":[{"id":"tk1","provider":"doubao","status":"running",'
                 '"source_node_id":"v1","provider_task_id":"hub_t1",'
                 '"result":{"account_id":"acc01"}}]}'))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".react-flow",timeout=30000); time.sleep(4.0)
        # 触发生成（让节点进入生成态）
        pg.evaluate("""()=>{const el=[...document.querySelectorAll('.react-flow__node')]
            .find(n=>n.innerText.includes('冻结测试'));
          const t=[...el.querySelectorAll('*')].find(x=>x.textContent.trim()==='冻结测试');
          const r=(t||el).getBoundingClientRect();
          window.__pt=[Math.round(r.x+r.width/2),Math.round(r.y+r.height/2)];}""")
        pt=pg.evaluate("()=>window.__pt")
        pg.mouse.click(pt[0],pt[1]); time.sleep(1.2)
        # 点发送（空节点有输入框）
        ta=pg.locator(".node-composer textarea")
        if ta.count():
            ta.fill("港口夕阳的航拍镜头"); time.sleep(0.4)
            sb=pg.locator(".node-composer button[title*='生成视频'], .node-composer .composer-send")
            if sb.count(): sb.first.click()
        time.sleep(3.0)

        def read_pct():
            return pg.evaluate("""()=>{const t=document.querySelector('.node-composer')?.parentElement
              ?.querySelector('.rounded-lg')?.innerText
              || document.body.innerText;
              const m=(t||'').match(/(\\d+)%/); return m?parseInt(m[1]):null;}""")
        def has_btn():
            return pg.locator("button", has_text="打开豆包网页端").count()>0

        p1=read_pct(); b1=has_btn()
        chk("① 等确认时出现「打开豆包网页端」按钮", b1)
        print("     冻结时进度:",p1,"%")
        # 采样 4 次看是否冻结
        ps=[]
        for i in range(4):
            time.sleep(1.2); ps.append(read_pct())
        print("     冻结期采样:",ps)
        chk("② 冻结期间进度不涨", len(set(ps))==1 or max(ps)-min(ps)<=1, f"{ps}")

        # ③ 用户确认 → message 变 → 解冻
        state["msg"]="任务 hub_t1 生成中…已等待 30 秒"
        time.sleep(4.0)
        b2=has_btn()
        chk("③ 确认后按钮消失", not b2)
        p2=read_pct()
        print("     解冻后进度:",p2,"%")
        chk("③ 解冻后从冻结值继续（不重头）", p2 is not None and p1 is not None and p2>=p1-1, f"{p1} → {p2}")
        # 继续涨
        ps2=[]
        for i in range(3):
            time.sleep(1.2); ps2.append(read_pct())
        print("     解冻后采样:",ps2)
        chk("④ 解冻后进度继续涨", ps2[-1]>ps2[0], f"{ps2}")

        print("页面错误:",errs[:2])
        if errs: fails.append("报错: "+errs[0])
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("✅ 全部通过" if not fails else "❌ 失败: "+"; ".join(fails)))
