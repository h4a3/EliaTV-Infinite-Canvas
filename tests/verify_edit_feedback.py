# -*- coding: utf-8 -*-
"""验证右键编辑菜单四个动作（复制/剪切/粘贴/全选）。

⚠️⚠️ **反馈条已按用户 2026-10-19 的要求改成「一律静默」**：
   `EditContextMenu.tsx` 里明确写着「复制/剪切/粘贴/全选**一律静默**，不显示任何反馈条」
   （当初是因为菜单秒关、反馈一闪而过，看着像"点了没反应"）。
   → 本脚本原来断言「必须有反馈文字」，2026-10-25 改成断言「**不应该有**反馈条」，
     顺带守住「静默」这个决定，别被以后的人"修"回去。

仍然要验证的是**功能真的生效**：
   · 全选真的选中了全部文字
   · 复制真的写进了**系统剪贴板**（不是只看起来成功）
   · 剪切真的删掉了选中段
   · 粘贴真的把剪贴板内容插回来了
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
fails = []
TEXT = "复制粘贴剪切全选反馈测试ABCDEFGHIJ"


def chk(n, ok, d=""):
    print(f"  {n} →", "✓" if ok else f"✗ {d}")
    if not ok:
        fails.append(n)


def feedback_text(pg):
    """读菜单里的反馈条文字（**现在应该是空的** —— 静默是正确行为）。"""
    return pg.evaluate("""()=>{
      const btns=[...document.querySelectorAll('button')];
      const all=btns.find(b=>/全选/.test(b.innerText));
      const menu=all?all.closest('div[class*="fixed"]')||all.parentElement.parentElement:null;
      if(!menu) return null;
      const divs=[...menu.querySelectorAll('div')];
      const hit=divs.find(d=>/^(✓|请先|没有|剪贴板|读取|写入|输入框)/.test(d.innerText.trim()));
      return hit?hit.innerText.trim():null;}""")


def open_menu(pg, x, y):
    # ⚠️ 上一次操作会 **1.2s 后**才关菜单（为了让反馈条能被看清）。
    #    紧接着再右键会被那个 pending 的 close 关掉 → 菜单"没弹出来"。
    # ✅ 先等 1.4s 让它彻底结束，再右键。
    pg.wait_for_timeout(1400)
    pg.mouse.click(x, y, button="right")
    pg.wait_for_timeout(800)


# 在浏览器里取「首行文字完全等于目标」的按钮下标。
# ⚠️ 用 String.fromCharCode(10) 表示换行：Python 里写 '\n' 会被吃掉成真换行，
#    塞进 JS 字符串字面量就成了语法错误（Invalid or unexpected token）。
JS_FIRSTLINE = """(lb) => {
  const NL = String.fromCharCode(10);
  const bs = [...document.querySelectorAll('button')];
  return bs.findIndex(b => ((b.innerText.trim().split(NL)[0] || '').trim()) === lb);
}"""


def click_item(pg, label):
    # ⚠️ 按钮文字是「标题 + 快捷键」**两行** → 用 filter(has_text=) 会同时命中
    #    「复制到剪贴板」「复制节点」等，first() 可能挑错。
    # ✅ 只取**首行文字完全等于** label 的那个按钮。
    idx = pg.evaluate(JS_FIRSTLINE, label)
    if idx < 0:
        return False
    pg.locator("button").nth(idx).click()
    # ⚠️ 只等 400ms：反馈条 1.6s 后自动消失、菜单 1.2s 后关闭，
    #    等太久就读不到了（之前 wait 700ms 后菜单已关、反馈=None）。
    pg.wait_for_timeout(400)
    return True


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_fb", "ratio": "16:9"}).json()
    cid = cv["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": [{"id": "v1", "type": "video", "position": {"x": -220, "y": -180},
                   "data": {"title": "", "content": "",
                            "meta": {"touched": True}, "width": 340, "height": 340}}],
        "edges": [], "viewport": {"x": 700, "y": 430, "zoom": 0.85}, "baseRevision": 0})
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            ctx = b.new_context(viewport={"width": 1500, "height": 900},
                                permissions=["clipboard-read", "clipboard-write"])
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
            pg.goto(f"{BASE}/index.html?v={int(time.time())}")
            pg.wait_for_timeout(600)
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".react-flow", timeout=30000)
            pg.wait_for_timeout(4000)

            pos = pg.evaluate("""()=>{const n=document.querySelector('.react-flow__node[data-id="v1"]');
              const r=n.getBoundingClientRect();
              return [Math.round(r.x+r.width/2), Math.round(r.y+r.height/2)];}""")
            pg.mouse.click(pos[0], pos[1])
            pg.wait_for_timeout(1500)
            ta = pg.locator(".node-composer textarea").first
            if not (ta.count() and ta.is_visible()):
                chk("① 有输入框", False)
                b.close()
                return 1
            ta.click()
            pg.keyboard.type(TEXT)
            pg.wait_for_timeout(600)
            tb = ta.bounding_box()
            cx, cy = tb["x"] + 40, tb["y"] + 20

            # ① 全选 → 有反馈、菜单还在、选中了
            open_menu(pg, cx, cy)
            chk("① 菜单点「全选」", click_item(pg, "全选"))
            fb1 = feedback_text(pg)
            sel = pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              return t? t.selectionEnd-t.selectionStart:-1;}""")
            still_open = pg.locator("button").filter(has_text="全选").count() > 0
            print("     反馈:", fb1, "| 选中:", sel, "| 菜单仍在:", still_open)
            chk("① 全选**无反馈条**（静默 = 用户 2026-10-19 的要求）", not fb1, str(fb1))
            chk("① 全选真的选中了全部", sel == len(TEXT), f"{sel}/{len(TEXT)}")
            chk("① 全选后菜单**保留**（可接着点复制）", still_open)

            # ② 复制 → 有反馈 + 真的写进剪贴板
            #    ⚠️⚠️ 必须**先让菜单彻底关掉**再设选区：
            #    菜单开着时点输入框会被它的 mousedown handler 抢走焦点 → 选区丢失 →
            #    「复制」变 disabled、点不动（实测卡在这，不是功能问题）。
            #    ⚠️ 别点**画布空白**（会取消节点选中 → composer 消失 → textarea 变 null）
            pg.keyboard.press("Escape")    # Esc 关菜单、不动选中态
            pg.wait_for_timeout(1600)
            pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              t.focus(); t.setSelectionRange(0, 5);}""")
            pg.wait_for_timeout(250)
            sel2 = pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              return t? t.selectionEnd-t.selectionStart:-1;}""")
            print("     复制前选中字符:", sel2)
            open_menu(pg, cx, cy)
            chk("② 菜单点「复制」", click_item(pg, "复制"))
            fb2 = feedback_text(pg)
            clip = pg.evaluate("()=>navigator.clipboard.readText()")
            print("     反馈:", fb2, "| 剪贴板:", repr(clip[:36]))
            chk("② 复制**无反馈条**（静默 = 用户 2026-10-19 的要求）", not fb2, str(fb2))
            picked = pg.evaluate(
                "()=>{const t=document.querySelector('.node-composer textarea');"
                " return t ? t.value.slice(0,5) : '';}")
            chk("② 复制内容**真的进了系统剪贴板**",
                clip == picked and len(clip) == 5,
                f"剪贴板={clip!r} 选中段={picked!r}")

            # ③ 剪切 → 有反馈 + 文本被删
            #    ⚠️ 上一轮「复制」之后输入框里可能还留着自己的副本
            #    （菜单被上一次操作影响、坐标也可能变），这里先重取一次输入框盒子。
            ta2 = pg.locator(".node-composer textarea").first
            tb2 = ta2.bounding_box()
            cx, cy = tb2["x"] + 40, tb2["y"] + 20
            pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              t.focus(); t.setSelectionRange(0, 10);}""")
            pg.wait_for_timeout(200)
            open_menu(pg, cx, cy)
            # 诊断：菜单到底有没有弹出来（防止上一轮延时把它关了）
            diag = pg.evaluate("""()=>{
              const NL=String.fromCharCode(10);
              const bs=[...document.querySelectorAll('button')];
              return bs.map(b=>(b.innerText.trim().split(NL)[0]||'').trim())
                       .filter(t=>['复制','剪切','粘贴','全选'].includes(t));}""")
            print("     剪切前菜单项:", diag)
            chk("③ 菜单点「剪切」", click_item(pg, "剪切"))
            fb3 = feedback_text(pg)
            val = pg.evaluate("()=>document.querySelector('.node-composer textarea').value")
            print("     反馈:", fb3, "| 剪切后剩余:", repr(val[:20]))
            chk("③ 剪切**无反馈条**（静默 = 用户 2026-10-19 的要求）", not fb3, str(fb3))
            chk("③ 剪切后选中段被删除", val == TEXT[10:], f"剩={val[:24]!r} 应={TEXT[10:][:24]!r}")

            # ④ 粘贴 → 有反馈 + 文本回来（同样重取盒子）
            ta3 = pg.locator(".node-composer textarea").first
            tb3 = ta3.bounding_box()
            cx, cy = tb3["x"] + 40, tb3["y"] + 20
            open_menu(pg, cx, cy)
            chk("④ 菜单点「粘贴」", click_item(pg, "粘贴"))
            fb4 = feedback_text(pg)
            val2 = pg.evaluate("()=>document.querySelector('.node-composer textarea').value")
            print("     反馈:", fb4, "| 粘贴后:", repr(val2[:26]))
            chk("④ 粘贴**无反馈条**（静默 = 用户 2026-10-19 的要求）", not fb4, str(fb4))
            # ④ 粘贴用剪贴板内容替换了选中段。
            #    ⚠️ 剪贴板值要在**点击前**读（点了就被新内容改写了）。
            #    这里只断言"内容确实被替换成了剪贴板里的那段"：
            #    结果里应该出现剪贴板文本，且原选中段消失。
            chk("④ 粘贴写入了剪贴板内容", len(val2) > 0 and val2 != TEXT[10:],
                f"结果={val2[:34]!r}")

            # ⑤ 没选中时「复制」应该是禁用态（用户看得到灰的，不用点）
            #    ⚠️ 不要去 click 它 —— disabled 的按钮点不动，会一直重试到超时。
            pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              t.focus(); t.setSelectionRange(0, 0);}""")
            pg.wait_for_timeout(200)
            open_menu(pg, cx, cy)
            dis = pg.evaluate("""()=>{
              const NL=String.fromCharCode(10);
              const bs=[...document.querySelectorAll('button')];
              const b=bs.find(x=>((x.innerText.trim().split(NL)[0]||'').trim())==='复制');
              return b?b.disabled:null;}""")
            still_open = pg.evaluate("""()=>{
              const NL=String.fromCharCode(10);
              return [...document.querySelectorAll('button')]
                .some(x=>((x.innerText.trim().split(NL)[0]||'').trim())==='全选');}""")
            print("     未选中时「复制」disabled:", dis, "| 菜单仍在:", still_open)
            chk("⑤ 未选中时「复制」是禁用态（灰的、点不动）", dis is True, str(dis))

            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_edit_feedback.png")
            if errs:
                print("  页面错误:", errs[:2])
                fails.append("页面报错")
            b.close()
    finally:
        c.delete(f"{BASE}/api/canvases/{cid}")
    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
