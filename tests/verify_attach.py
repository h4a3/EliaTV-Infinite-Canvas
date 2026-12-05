# -*- coding: utf-8 -*-
"""验证：＋ 菜单展开 / 本地上传成胶囊 / 素材库添加 / agent 收到图片"""
import time, base64, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_img","ratio":"16:9"}).json(); cid=cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={"nodes":[],"edges":[],
  "viewport":{"x":560,"y":450,"zoom":0.85},"baseRevision":0}).raise_for_status()
fails=[]
def chk(n,ok,d=""):
    print(f"  {n} →","✓" if ok else f"✗ {d}")
    if not ok: fails.append(n)

# 造一张 2x2 红蓝 png 上传到素材库，供「素材库添加」用
PNG = base64.b64decode(
 "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAFElEQVR42mP8z8BQz0AEYBxVSF+FABJADveWkH6oAAAAAElFTkSuQmCC")
files={"file":("__probe_img.png",PNG,"image/png")}
r=c.post(BASE+"/api/files",files=files,data={"kind":"image"})
up=r.json(); print("上传:",up.get("id"),up.get("name"))

try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1400,"height":900})
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".react-flow",timeout=30000); time.sleep(4.0)
        pg.locator("[title='打开 AI 对话栏']").first.click(); time.sleep(1.5)

        # ① ＋ 菜单
        btn=pg.locator("[title='添加图片附件']")
        chk("① ＋ 按钮存在", btn.count()>0)
        btn.first.click(); time.sleep(1.0)
        menu=pg.locator(".mp-panel").count()
        chk("① 点击展开菜单", menu>0)
        txt=pg.evaluate("()=>document.querySelector('.mp-panel')?.innerText.replace(/\\n+/g,'|')") if menu else ""
        print("     菜单内容:",txt)
        chk("① 含「本地上传」", "本地上传" in txt)
        chk("① 含「素材库添加」", "素材库添加" in txt)
        # 位置：在按钮上方
        g=pg.evaluate("""()=>{const p=document.querySelector('.mp-panel');
          const b=[...document.querySelectorAll('button')].find(x=>x.title==='添加图片附件');
          const pr=p.getBoundingClientRect(), br=b.getBoundingClientRect();
          return {above: pr.y+pr.height<=br.y, inView: pr.x>=0&&pr.y>=0&&pr.right<=innerWidth&&pr.bottom<=innerHeight};}""")
        chk("① 展开在按钮上方且在视口内", g['above'] and g['inView'], str(g))
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_attach_menu.png")

        # ② 本地上传 → 胶囊
        pg.locator("input[type=file][accept*=png]").first.set_input_files(
            {"name":"local_test.png","mimeType":"image/png","buffer":PNG})
        time.sleep(1.2)
        chips=pg.locator(".ds-img-chip").count()
        chk("② 本地上传生成胶囊", chips==1, f"chips={chips}")
        if chips:
            t=pg.locator(".ds-img-chip").first.inner_text().replace("\n"," ")
            print("     胶囊:",t)
            img_ok=pg.evaluate("()=>{const i=document.querySelector('.ds-img-chip img');return i?i.naturalWidth>0:false}")
            chk("② 胶囊缩略图真实渲染", img_ok)

        # ③ ＋ 再点关闭
        btn.first.click(); time.sleep(0.4)
        pg.evaluate("()=>{}")
        btn.first.click(); time.sleep(0.4)
        btn.first.click(); time.sleep(0.8)
        chk("③ 再次点击关闭菜单", pg.locator(".mp-panel").count()==0)

        # ④ 素材库添加
        btn.first.click(); time.sleep(0.8)
        pg.evaluate("()=>[...document.querySelectorAll('.mp-item b')].find(x=>x.textContent==='素材库添加')?.closest('button')?.click()"); time.sleep(2.0)
        cells=pg.locator(".lib-cell").count()
        chk("④ 素材库面板列出图片", cells>0, f"cells={cells}")
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_attach_lib.png")
        if cells:
            pg.evaluate("()=>document.querySelector('.lib-cell')?.click()"); time.sleep(2.0)
            n=pg.locator(".ds-img-chip").count()
            chk("④ 选中后加入胶囊", n>=1, f"chips={n}")

        # ⑤ 点 × 移除
        before=pg.locator(".ds-img-chip").count()
        if before: pg.locator(".ds-chip-x").first.click(); time.sleep(0.6)
        chk("⑤ 点 × 移除一个胶囊", pg.locator(".ds-img-chip").count()==before-1,
            f"{before} → {pg.locator('.ds-img-chip').count()}")

        # ⑥ 发送时带上 images（拦截请求）
        sent={}
        def on_req(r):
            if "/api/chat/stream" in r.request.url:
                try: sent.update(r.request.post_data_json or {})
                except: pass
            r.continue_()
        pg.route("**/api/chat/stream", on_req)
        pg.route("**/api/chat/models", lambda r: r.fulfill(status=200,content_type="application/json",
            body='{"chat":[{"id":"custom:x","model":"m","name":"测试模型","kind":"chat"}]}'))
        pg.reload(); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".react-flow",timeout=30000); time.sleep(4.5)
        pg.locator("[title='打开 AI 对话栏']").first.click(); time.sleep(1.5)
        mb=pg.locator("[title*='选择模型']").first
        if mb.count():
            mb.click(); time.sleep(0.8)
            if pg.locator(".mp-item").count(): pg.locator(".mp-item").first.click(); time.sleep(0.8)
        # 从素材库加一张
        pg.locator("[title='添加图片附件']").first.click(); time.sleep(0.8)
        pg.evaluate("()=>[...document.querySelectorAll('.mp-item b')].find(x=>x.textContent==='素材库添加')?.closest('button')?.click()"); time.sleep(1.5)
        if pg.locator(".lib-cell").count():
            pg.evaluate("()=>document.querySelector('.lib-cell')?.click()"); time.sleep(2.0)
        chk("⑥ 素材库加图成功", pg.locator(".ds-img-chip").count()==1)
        # ⚠️ 对话栏输入框已改成 contentEditable div（.ds-ce[data-ph]），2026-10-25 修
        pg.fill(".ds-ce[data-ph*='开始你的创作']","这张图里有什么？")
        pg.keyboard.press("Enter"); time.sleep(3.0)
        ims=sent.get("images")
        chk("⑥ 请求带 images", bool(ims) and len(ims)==1, f"images={str(ims)[:120]}")
        if ims:
            print("     mime:",ims[0].get("mime")," b64 长度:",len(ims[0].get("b64") or ""))
            chk("⑥ b64 是纯 base64（无 data: 前缀）", not (ims[0].get("b64") or "").startswith("data:"))
        chk("⑥ 发送后清空胶囊", pg.locator(".ds-img-chip").count()==0)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_attach_done.png")
        print("页面错误:",errs[:3])
        if errs: fails.append("报错: "+errs[0])
        b.close()
finally:
    try: c.delete(f"{BASE}/api/files/{up['id']}")
    except: pass
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("✅ 全部通过" if not fails else "❌ 失败: "+"; ".join(fails)))
