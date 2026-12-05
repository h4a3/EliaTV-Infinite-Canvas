# -*- coding: utf-8 -*-
"""验证三个锚点面板（模型 / Skill / ＋）都能「再点一次按钮关闭」。
   ⚠️ 必须用 Playwright 真实鼠标 click：el.click() 不触发 mousedown，
      会把这个 bug 整个掩盖掉（上一轮就差点被它骗过去）。"""
import time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_tg","ratio":"16:9"}).json(); cid=cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={"nodes":[],"edges":[],
  "viewport":{"x":560,"y":450,"zoom":0.85},"baseRevision":0}).raise_for_status()
fails=[]
def chk(n,ok,d=""):
    print(f"  {n} →","✓" if ok else f"✗ {d}")
    if not ok: fails.append(n)
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1400,"height":900})
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".react-flow",timeout=30000); time.sleep(4.0)
        pg.locator("[title='打开 AI 对话栏']").first.click(); time.sleep(1.5)

        for label, sel, title in [
            ("模型选择", ".mp-panel", "选择模型"),
            ("选择 Skill", ".mp-panel", "选择 Skill"),
            ("＋ 附件", ".mp-panel", "添加图片附件"),
        ]:
            btn = pg.locator(f"[title*='{title}']")
            if btn.count()==0:
                chk(f"{label} 按钮存在", False); continue
            btn.first.click(); time.sleep(1.0)
            n_open = pg.locator(sel).count()
            btn.first.click(); time.sleep(0.9)
            n_close = pg.locator(sel).count()
            chk(f"{label} 开→再点关", n_open>0 and n_close==0, f"开={n_open} 再点={n_close}")
            # 再确认还能重新打开（排除「关死了打不开」）
            btn.first.click(); time.sleep(0.8)
            n_reopen = pg.locator(sel).count()
            chk(f"{label} 关闭后仍能再打开", n_reopen>0, f"reopen={n_reopen}")
            btn.first.click(); time.sleep(0.6)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_toggle_done.png")
        print("页面错误:",errs[:2])
        if errs: fails.append("报错: "+errs[0])
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("✅ 全部通过" if not fails else "❌ 失败: "+"; ".join(fails)))
