# -*- coding: utf-8 -*-
"""验证：① 上传素材按钮已删 ② 面板水平居中于按钮（正上方）"""
import time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_pos","ratio":"16:9"}).json(); cid=cv["id"]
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

        # ① 上传素材按钮已删
        n=pg.locator("[title='上传素材']").count()
        chk("① 上传素材按钮已删除", n==0, f"仍有 {n} 个")
        # 工具行现在应该有：＋ / 模型 / Skill / 手势 / 发送
        titles=pg.evaluate("""()=>[...document.querySelectorAll('aside .ds-tool')].map(b=>b.title)""")
        print("     工具行:",titles)
        chk("① 工具行不含上传素材", not any('上传素材' in t for t in titles))

        # ② 各面板水平居中于按钮
        for label, title in [("＋ 附件","添加图片附件"),("模型","选择模型"),("Skill","选择 Skill")]:
            btn=pg.locator(f"[title*='{title}']").first
            btn.click(); time.sleep(1.0)
            m=pg.evaluate("""([t])=>{
              const p=document.querySelector('.mp-panel');
              if(!p) return null;
              const b=[...document.querySelectorAll('button')].find(x=>(x.title||'').includes(t));
              const pr=p.getBoundingClientRect(), br=b.getBoundingClientRect();
              return {dcx:Math.abs((pr.x+pr.width/2)-(br.x+br.width/2)),
                      above: pr.y+pr.height<=br.y,
                      inView: pr.x>=0&&pr.right<=innerWidth&&pr.y>=0&&pr.bottom<=innerHeight};}""",[title])
            if not m:
                chk(f"② {label} 面板展开", False); continue
            print(f"     {label} 中心偏差 {m['dcx']:.1f}px（面板宽决定，贴边时无法为0）")
            chk(f"② {label} 水平位置合理", m['dcx']<=60 and m['inView'], str(m))
            chk(f"② {label} 在按钮上方且在视口内", m['above'] and m['inView'], str(m))
            btn.click(); time.sleep(0.6)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_pos_center.png")
        print("页面错误:",errs[:2])
        if errs: fails.append("报错: "+errs[0])
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("✅ 全部通过" if not fails else "❌ 失败: "+"; ".join(fails)))
