# -*- coding: utf-8 -*-
"""验证：多线程并发生成 —— 多个视频节点同时提交，后端并行跑（各占一个账号）"""
import sys, time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_conc","ratio":"16:9"}).json(); cid=cv["id"]
# 造 3 个视频节点
nodes=[{"id":f"v{i}","type":"video","position":{"x":-380+i*380,"y":-200},
        "data":{"title":f"并发生成{i}","content":f"第{i}个视频的提示词内容",
                "meta":{"touched":True},"width":320,"height":320}} for i in range(3)]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={"nodes":nodes,"edges":[],
  "viewport":{"x":600,"y":420,"zoom":0.9},"baseRevision":0}).raise_for_status()
fails=[]
def chk(n,ok,d=""):
    print(f"  {n} →","✓" if ok else f"✗ {d}")
    if not ok: fails.append(n)
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1600,"height":950})
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".react-flow",timeout=30000); time.sleep(4.5)

        # 依次点三个节点并提交（不等前一个完成）
        for i in range(3):
            # ⚠️ 按**序号**定位：视频节点无数据时标题是「视频节点 N」，
            #    不是 data.title —— 按标题找会找不到（这个坑踩过）。
            pt=pg.evaluate("""(i)=>{const el=[...document.querySelectorAll('.react-flow__node')][i];
              if(!el) return null;
              const r=el.getBoundingClientRect();
              return [Math.round(r.x+r.width/2),Math.round(r.y+22)];}""",i)
            if not pt: chk(f"找到节点{i}", False); continue
            pg.mouse.click(pt[0],pt[1]); time.sleep(0.8)
            ta=pg.locator(".node-composer textarea")
            if ta.count():
                ta.fill(f"第{i}个视频的提示词内容"); time.sleep(0.3)
                sb=pg.locator(".node-composer .composer-send, .node-composer button[title*='生成视频']")
                if sb.count():
                    sb.first.click()
                    print(f"  已提交节点{i}")
            time.sleep(1.2)

        time.sleep(8.0)
        # 查 hub 任务：应有多个 running、占用不同账号
        ts=c.get(BASE+"/api/hub/tasks").json().get('tasks',[])
        running=[t for t in ts if t.get('status')=='running']
        accts=[t.get('account_id') for t in running]
        print("  hub 任务:", [(t.get('id'),t.get('status'),t.get('account_id')) for t in ts[:5]])
        print("  running 数:",len(running),"| 占用账号:",accts)
        chk("① 多个任务同时 running", len(running)>=2, f"只有 {len(running)} 个")
        chk("① 排队的任务不占账号", len(running)<=2, f"{len(running)} 个")
        chk("② 并行任务占用**不同账号**", len(set(accts))==len(accts) and len(accts)>=2, str(accts))

        # ③ 画布上多个节点都显示生成态
        gen=pg.evaluate("""()=>document.querySelectorAll('.node-composer .composer-send').length""")
        ov=pg.evaluate("""()=>[...document.querySelectorAll('.react-flow__node')]
            .filter(n=>n.innerText.includes('生成中')||n.innerText.includes('正在提交')).length""")
        print("  显示生成中的节点数:",ov)
        chk("③ 多个节点同时显示生成态", ov>=2, f"{ov} 个")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_concurrent.png")
        print("页面错误:",errs[:2])
        if errs: fails.append("报错: "+errs[0])
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("✅ 全部通过" if not fails else "❌ 失败: "+"; ".join(fails)))
