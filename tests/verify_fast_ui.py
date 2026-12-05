# -*- coding: utf-8 -*-
"""验证两处「去掉不必要的等待」（用户 2026-10-19）：
  ① 输入框右键复制/剪切/粘贴 → **立即**关菜单（不卡 1.2 秒）
  ② 图片节点点生成 → **立刻**显示「生成中 N%」，浮层不再闪一下消失
"""
import base64
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CID = "__fast_ui__"
fails = []

PNG_B64 = base64.b64encode(
    open("E:/EliaTV-Infinite-Canvas/data/files/000715c47126.png", "rb").read()).decode()


def chk(n, ok, d=""):
    print(f"  {n} →", "✓" if ok else f"✗ {d}")
    if not ok:
        fails.append(n)


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    cv = c.post(f"{BASE}/api/canvases", json={"name": "_tmp_fast", "ratio": "16:9"}).json()
    c.put(f"{BASE}/api/canvases/{cv['id']}/graph", json={
        "nodes": [{"id": "v1", "type": "video", "position": {"x": -260, "y": -200},
                   "data": {"title": "", "content": "", "meta": {"touched": True},
                            "width": 340, "height": 340}},
                  {"id": "i1", "type": "image", "position": {"x": 140, "y": -200},
                   "data": {"title": "", "content": "一朵云", "meta": {"touched": True},
                            "width": 320, "height": 320}}],
        "edges": [], "viewport": {"x": 760, "y": 440, "zoom": 0.85}, "baseRevision": 0})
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
            pg.goto(f"{BASE}/#/c/{cv['id']}")
            pg.wait_for_selector(".react-flow", timeout=30000)
            pg.wait_for_timeout(4200)

            # ── ① 复制立即关菜单 ──
            pos = pg.evaluate("""()=>{const n=document.querySelector(
                '.react-flow__node[data-id="v1"]');
              const r=n.getBoundingClientRect();
              return [Math.round(r.x+r.width/2), Math.round(r.y+r.height/2)];}""")
            pg.mouse.click(pos[0], pos[1])
            pg.wait_for_timeout(1500)
            ta = pg.locator(".node-composer textarea").first
            ta.click()
            pg.keyboard.type("测试立即关闭的复制功能ABCDEFG")
            pg.wait_for_timeout(500)
            tb = ta.bounding_box()
            cx, cy = tb["x"] + 40, tb["y"] + 20
            pg.evaluate("""()=>{const t=document.querySelector('.node-composer textarea');
              t.focus(); t.setSelectionRange(0, 4);}""")
            pg.wait_for_timeout(250)
            pg.mouse.click(cx, cy, button="right")
            pg.wait_for_timeout(800)
            idx = pg.evaluate("""()=>{const NL=String.fromCharCode(10);
              return [...document.querySelectorAll('button')].findIndex(x=>
                ((x.innerText.trim().split(NL)[0]||'').trim())==='复制');}""")
            pg.locator("button").nth(idx).click()
            # 立刻（150ms）就应消失
            pg.wait_for_timeout(150)
            closed_150 = pg.locator("button").filter(has_text="全选").count() == 0
            pg.wait_for_timeout(1500)
            closed_1600 = pg.locator("button").filter(has_text="全选").count() == 0
            clip = pg.evaluate("()=>navigator.clipboard.readText()")
            print(f"     150ms 已关={closed_150} | 1600ms 已关={closed_1600} | 剪贴板={clip!r}")
            chk("① 复制后**立即**关菜单（≤300ms）", closed_150)
            chk("① 复制功能仍生效", clip == "测试立即", repr(clip))

            # ── ② 图片节点点生成 → 浮层不闪退 ──
            ipos = pg.evaluate("""()=>{const n=document.querySelector(
                '.react-flow__node[data-id="i1"]');
              const r=n.getBoundingClientRect();
              return [Math.round(r.x+r.width/2), Math.round(r.y+r.height/2)];}""")
            pg.mouse.click(ipos[0], ipos[1])
            pg.wait_for_timeout(1200)
            ta2 = pg.locator(".node-composer textarea").first
            if ta2.count() and ta2.is_visible():
                ta2.click()
                pg.keyboard.type("一朵白云")
                pg.wait_for_timeout(400)
                # 点生成
                gen = pg.locator(
                    ".node-composer button[title*='生成图片'], .node-composer .composer-send"
                ).first
                if gen.count():
                    gen.click()
                    # 每 250ms 采样：浮层必须**连续存在**，不能中途消失
                    # ⚠️ 判定用 body 整体文本 + 宽松正则：
                    #   「生成中」和「N%」之间可能有图标/空格，
                    #   要求它们在同一段文字里会永远匹配不上（假失败）。
                    samples = []
                    for k in range(10):
                        pg.wait_for_timeout(250)
                        st = pg.evaluate(
                            """()=>{const t=document.body.innerText || '';
                              const m=t.match(/(\\d+)%/);
                              return {on:/生成中/.test(t), pct:m?m[1]:null};}""")
                        samples.append(st["on"])
                        print(f"       t+{250*(k+1)}ms  生成中={st['on']}  进度={st['pct']}%")
                    print("     浮层采样:", samples)
                    chk("② 生成浮层从点下就**连续**显示（不闪退）",
                        bool(samples) and all(samples), str(samples))
                    pct = pg.evaluate("""()=>{const t=document.body.innerText;
                      const m=t.match(/(\\d+)%/); return m?m[1]:null;}""")
                    print("     当前进度:", pct, "%")
                    chk("② 已在报百分比", pct is not None, str(pct))
                else:
                    chk("② 找到生成按钮", False)
            else:
                chk("② 图片节点有输入框", False)

            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_fast_ui.png")
            if errs:
                print("  页面错误:", errs[:2])
                fails.append("页面报错")
            b.close()
    finally:
        c.delete(f"{BASE}/api/canvases/{cv['id']}")
    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
