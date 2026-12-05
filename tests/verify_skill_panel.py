# -*- coding: utf-8 -*-
"""验证 Skill 面板：上方展开 / 再次点击关闭 / 读设置库 / 胶囊删除 / 注入后端"""
import time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_sk2","ratio":"16:9"}).json(); cid=cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={"nodes":[],"edges":[],
  "viewport":{"x":560,"y":450,"zoom":0.85},"baseRevision":0}).raise_for_status()
fails=[]
def chk(name, ok, detail=""):
    print(f"  {name} →", "✓" if ok else f"✗ {detail}")
    if not ok: fails.append(name)
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1400,"height":900})
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".react-flow",timeout=30000); time.sleep(4.0)
        pg.locator("[title='打开 AI 对话栏']").first.click(); time.sleep(1.5)
        btn=pg.locator("[title*='选择 Skill']")
        chk("Skill 按钮存在", btn.count()>0)

        # ① 点开
        btn.first.click(); time.sleep(1.2)
        opened = pg.locator(".mp-panel").count()>0
        chk("① 点击后面板展开", opened)
        if not opened: raise SystemExit(1)

        # ② 位置：在按钮上方 + 在视口内
        g=pg.evaluate("""()=>{const p=document.querySelector('.mp-panel');
          const b=[...document.querySelectorAll('button')].find(x=>(x.title||'').includes('Skill'));
          const pr=p.getBoundingClientRect(), br=b.getBoundingClientRect();
          return {p:[pr.x,pr.y,pr.width,pr.height],b:[br.x,br.y],vp:[innerWidth,innerHeight]};}""")
        above = g['p'][1]+g['p'][3] <= g['b'][1]
        inview = g['p'][0]>=0 and g['p'][1]>=0 and g['p'][0]+g['p'][2]<=g['vp'][0] and g['p'][1]+g['p'][3]<=g['vp'][1]
        chk("② 展开在按钮上方", above, f"panel={g['p']} btn={g['b']}")
        chk("② 完全在视口内", inview, f"vp={g['vp']}")

        # ③ 读设置里的 skill 库（名称 + 路径标签 + 描述）
        items = pg.evaluate("""()=>[...document.querySelectorAll('.sk-item')].map(x=>({
            name:x.querySelector('b')?.textContent, slug:x.querySelector('.sk-slug')?.textContent,
            desc:x.querySelector('.sk-desc')?.textContent||null}))""")
        chk("③ 列出设置库里的 Skill", len(items)>0, f"items={items}")
        print("     列表:", items)
        chk("③ 每项有路径标签", all(i['slug'] for i in items))
        chk("③ 每项有描述", all(i['desc'] for i in items))

        # ④ 搜索
        pg.fill(".sk-search input", "框选"); time.sleep(0.5)
        n1=pg.locator(".sk-item").count()
        pg.fill(".sk-search input", "zzz不存在"); time.sleep(0.5)
        n0=pg.locator(".sk-item").count()
        chk("④ 搜索过滤", n1>0 and n0==0, f"匹配={n1} 不匹配={n0}")
        pg.fill(".sk-search input", ""); time.sleep(0.4)

        # ⑤ 再次点击按钮 → 关闭
        btn.first.click(); time.sleep(0.8)
        chk("⑤ 再次点击按钮关闭面板", pg.locator(".mp-panel").count()==0)
        # 再点开
        btn.first.click(); time.sleep(0.9)

        # ⑥ 选一个 skill → 输入框出现胶囊
        pg.locator(".sk-item").first.click(); time.sleep(0.9)
        chip = pg.locator(".ds-skill-chip").count()
        # ⚠️ contentEditable 没有 input_value()，用 inner_text()（2026-10-25 修）
        ta = pg.locator(".ds-ce[data-ph*='开始你的创作']").inner_text()
        chk("⑥ 输入框出现 Skill 胶囊", chip==1, f"chip={chip}")
        chk("⑥ 胶囊未污染 textarea", "【Skill" not in ta, f"ta={ta!r}")
        print("     胶囊文本:", pg.locator(".ds-skill-chip").inner_text().replace("\n"," ") if chip else "(无)")

        # ⑦ 点 × 删除
        pg.locator(".ds-chip-x").first.click(); time.sleep(0.7)
        chip2 = pg.locator(".ds-skill-chip").count()
        chk("⑦ 点 × 删除胶囊", chip2==0, f"还剩 {chip2}")

        # ⑧ Skill 正文确实传给后端（拦截请求看 skill_paths）
        sent={}
        def on_req(r):
            if "/api/chat/stream" in r.request.url:
                try: sent.update(r.request.post_data_json or {})
                except: pass
            r.continue_()
        pg.route("**/api/chat/stream", on_req)
        # 需要模型才能发，mock 一个
        pg.route("**/api/chat/models", lambda r: r.fulfill(status=200,content_type="application/json",
            body='{"chat":[{"id":"custom:x","model":"m","name":"测试模型","kind":"chat"}]}'))
        pg.reload(); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".react-flow",timeout=30000); time.sleep(4.5)
        pg.locator("[title='打开 AI 对话栏']").first.click(); time.sleep(1.5)
        # 选模型
        mb=pg.locator("[title*='选择模型']").first
        if mb.count():
            mb.click(); time.sleep(0.8)
            mi=pg.locator(".mp-item").first
            if mi.count(): mi.click(); time.sleep(0.8)
        # 选 skill
        pg.locator("[title*='选择 Skill']").first.click(); time.sleep(1.0)
        pg.locator(".sk-item").first.click(); time.sleep(0.8)
        chk("⑧ 再次选中胶囊", pg.locator(".ds-skill-chip").count()==1)
        pg.fill(".ds-ce[data-ph*='开始你的创作']","你好")
        pg.keyboard.press("Enter"); time.sleep(2.5)
        sp = sent.get("skill_paths")
        chk("⑧ 请求带上 skill_paths", bool(sp) and len(sp)==1, f"skill_paths={sp}")
        print("     发送的 skill_paths:", sp)

        # ⑨ 删除后不再发送
        pg.locator(".ds-chip-x").first.click(); time.sleep(0.6)
        sent.clear()
        pg.fill(".ds-ce[data-ph*='开始你的创作']","再问一次")
        pg.keyboard.press("Enter"); time.sleep(2.0)
        chk("⑨ 删除后不再带 skill_paths", "skill_paths" not in sent, f"sent={sent.get('skill_paths')}")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_skill_panel.png")
        print("页面错误:", errs[:3])
        if errs: fails.append("页面报错: "+errs[0])
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("✅ 全部通过" if not fails else "❌ 失败: "+"; ".join(fails)))
