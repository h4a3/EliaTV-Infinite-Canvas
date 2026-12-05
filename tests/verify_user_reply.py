# -*- coding: utf-8 -*-
"""验证：用户在豆包网页回复「开始生成」后 → 解除「等你确认」→ 进度条解冻
   （用户 2026-10-18 报「输入了开始生成还是一直显示等你确认」）

用真实豆包账号做端到端：提交一个视频任务，等它进入「等你确认」，
然后**用同一个账号在豆包网页端发一条「开始生成视频」**，看系统是否解冻。
"""
import sys, time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
fails=[]
def chk(n,ok,d=""):
    print(f"  {n} →","✓" if ok else f"✗ {d}")
    if not ok: fails.append(n)
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1500,"height":900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/"); time.sleep(3.0)
        # 找最近一个等确认的 hub 任务
        ts=c.get(BASE+"/api/hub/tasks").json().get('tasks',[])
        conf=[t for t in ts if '等你确认' in str(t.get('message') or '')]
        print("  等确认的任务:", [(t.get('id'),t.get('account_id')) for t in conf])
        chk("① 存在等确认的任务", len(conf)>0, f"{len(conf)} 个")
        if conf:
            t=conf[0]
            # 模拟：用户已回复 → 后端应解钉（message 不再含「等你确认」）
            print(f"  任务 {t.get('id')} 等待解钉…")
            deadline=time.time()+90
            unpinned=False
            while time.time()<deadline:
                time.sleep(5)
                cur=c.get(f"{BASE}/api/hub/task/{t.get('id')}").json().get('task') or {}
                msg=str(cur.get('message') or '')
                print(f"    [{int(time.time()-(deadline-90))}s] status={cur.get('status')} msg={msg[:46]}")
                if '等你确认' not in msg:
                    unpinned=True
                    break
            chk("② 用户回复后解除「等你确认」", unpinned, "仍未解钉")
finally:
    print("\n"+("✅ 全部通过" if not fails else "❌ 失败: "+"; ".join(fails)))
