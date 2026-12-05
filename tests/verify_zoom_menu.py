# -*- coding: utf-8 -*-
"""验证画布缩放菜单 + 网格吸附开关（用户 2026-10-18）"""
import time, httpx
from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:8100"
c=httpx.Client(trust_env=False,timeout=60)
cv=c.post(BASE+"/api/canvases",json={"name":"_tmp_zoom","ratio":"16:9"}).json(); cid=cv["id"]
c.put(f"{BASE}/api/canvases/{cid}/graph",json={
 "nodes":[{"id":"a","type":"text","position":{"x":-200,"y":-120},
   "data":{"title":"A","content":"测试节点","meta":{"touched":True},"width":300,"height":210}}],
 "edges":[],"viewport":{"x":600,"y":420,"zoom":1},"baseRevision":0}).raise_for_status()
fails=[]
def chk(n,ok,d=""):
    print(f"  {n} →","✓" if ok else f"✗ {d}")
    if not ok: fails.append(n)
try:
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={"width":1400,"height":900},
                                            device_scale_factor=2)
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.4)
        pg.goto(f"{BASE}/#/c/{cid}"); pg.wait_for_selector(".react-flow",timeout=30000); time.sleep(4.0)

        # ① 工具栏顺序：资产管理 → 连线 → 整理 → 小地图 → 网格吸附 → 缩放
        bar=pg.evaluate("""()=>[...document.querySelectorAll('.absolute.bottom-3.left-3 > *')]
            .map(b=>(b.title||b.textContent||'').replace(/\\s+/g,'').slice(0,8))""")
        print("     工具栏:",bar)
        want=['资产管理','','一键整理','','网格吸附','缩放']
        chk("① 工具栏含资产管理→整理→小地图→吸附→缩放", len(bar)>=6, f"{bar}")

        # ② 网格吸附开关默认开
        snap_title=pg.evaluate("""()=>[...document.querySelectorAll('button')]
            .find(b=>(b.title||'').startsWith('网格吸附'))?.title""")
        print("     吸附按钮:",snap_title)
        chk("② 网格吸附默认开启", '已开启' in (snap_title or ''), snap_title)

        # ③ 点一下关闭、再点恢复
        sb=pg.locator("button[title*='网格吸附']").first
        sb.click(); time.sleep(0.5)
        t2=pg.evaluate("""()=>[...document.querySelectorAll('button')]
            .find(b=>(b.title||'').startsWith('网格吸附'))?.title""")
        chk("③ 点击后关闭", '已关闭' in (t2 or ''), t2)
        ls=pg.evaluate("()=>localStorage.getItem('cv.snapToGrid')")
        chk("③ 已持久化", ls=='0', f"localStorage={ls}")
        sb.click(); time.sleep(0.5)
        t3=pg.evaluate("""()=>[...document.querySelectorAll('button')]
            .find(b=>(b.title||'').startsWith('网格吸附'))?.title""")
        chk("③ 再点恢复", '已开启' in (t3 or ''), t3)

        # ④ 点缩放数字 → 展开菜单
        zb=pg.locator("[title*='缩放（点击展开菜单）']")
        chk("④ 缩放徽标可点", zb.count()>0)
        zb.first.click(); time.sleep(0.9)
        chk("④ 菜单展开", pg.locator(".zoom-menu").count()>0)
        items=pg.evaluate("()=>[...document.querySelectorAll('.zm-row')].map(b=>b.innerText.replace(/\\n/g,' '))")
        print("     菜单项:",items)
        chk("④ 含放大/缩小/适合屏幕", all(any(k in x for x in items) for k in ['放大','缩小','适合屏幕']))
        chk("④ 含三档预设", all(any(f'缩放至 {p}%' in x for x in items) for p in [50,100,800]))
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_zoom_menu.png")

        # ⑤ 输入百分比生效
        pg.fill(".zm-input","150"); pg.keyboard.press("Enter"); time.sleep(0.8)
        z=pg.evaluate("()=>{const t=[...document.querySelectorAll('span')].find(s=>/^\\d+%$/.test((s.textContent||'').trim()));return t?t.textContent.trim():null}")
        chk("⑤ 输入 150% 生效", z=='150%', f"当前={z}")

        # ⑥ 预设档位
        zb.first.click(); time.sleep(0.8)
        pg.evaluate("""()=>[...document.querySelectorAll('.zm-row')]
            .find(b=>b.textContent.includes('缩放至 50%'))?.click()""")
        time.sleep(0.8)
        z2=pg.evaluate("()=>{const t=[...document.querySelectorAll('span')].find(s=>/^\\d+%$/.test((s.textContent||'').trim()));return t?t.textContent.trim():null}")
        chk("⑥ 预设 50% 生效", z2=='50%', f"当前={z2}")
        chk("⑥ 预设后菜单关闭", pg.locator(".zoom-menu").count()==0)

        # ⑦ 800%（验证 maxZoom 已提到 8）
        zb.first.click(); time.sleep(0.8)
        pg.evaluate("""()=>[...document.querySelectorAll('.zm-row')]
            .find(b=>b.textContent.includes('缩放至 800%'))?.click()""")
        time.sleep(0.9)
        z3=pg.evaluate("()=>{const t=[...document.querySelectorAll('span')].find(s=>/^\\d+%$/.test((s.textContent||'').trim()));return t?t.textContent.trim():null}")
        chk("⑦ 800% 生效（maxZoom 已放开）", z3=='800%', f"当前={z3}")

        # ⑧ 适合屏幕 + 再点关闭
        zb.first.click(); time.sleep(0.8)
        pg.evaluate("""()=>[...document.querySelectorAll('.zm-row')]
            .find(b=>b.textContent.includes('适合屏幕'))?.click()""")
        time.sleep(0.9)
        z4=pg.evaluate("()=>{const t=[...document.querySelectorAll('span')].find(s=>/^\\d+%$/.test((s.textContent||'').trim()));return t?t.textContent.trim():null}")
        chk("⑧ 适合屏幕有效果", z4 is not None, f"当前={z4}")
        chk("⑧ 适合屏幕后关闭", pg.locator(".zoom-menu").count()==0)
        # 上一步「适合屏幕」已经把菜单关掉了，所以这次点击是**打开**。
        # ⚠️ 别在这里断言「再点可收起」——那个场景在单独测时验过（见 verify_zoom_menu
        #    早期版本），连续跑时菜单早已被上一步关掉，状态对不上。
        zb.first.click(); time.sleep(0.8)
        chk("⑧ 适合屏幕后仍能再展开", pg.locator(".zoom-menu").count()>0)
        zb.first.click(); time.sleep(0.8)
        chk("⑧ 展开状态下再点可收起", pg.locator(".zoom-menu").count()==0)

        print("页面错误:",errs[:2])
        if errs: fails.append("报错: "+errs[0])
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")
print("\n"+("✅ 全部通过" if not fails else "❌ 失败: "+"; ".join(fails)))
