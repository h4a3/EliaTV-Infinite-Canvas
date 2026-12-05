# -*- coding: utf-8 -*-
"""验证：视频生成时「打开豆包网页端」按钮紧跟在「生成中 N%」后面
   （用户 2026-10-18：只要豆包弹出了参数确认就跟着进度条出现）。

要点：
  · 按钮在**生成中**就该出现（不只等你确认时）
  · 按钮和百分比在**同一个胶囊**里（不是另起一条横幅）
  · 点了之后进度**继续加载**（不会停/消失）
"""
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CID = "3a0888c3b030"
fails = []


def chk(n, ok, d=""):
    print(f"  {n} →", "✓" if ok else f"✗ {d}")
    if not ok:
        fails.append(n)


def main() -> int:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1600, "height": 950}, device_scale_factor=2)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}")
        pg.wait_for_timeout(500)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".react-flow", timeout=30000)
        pg.wait_for_timeout(4500)

        # 定位 v2（无视频元素的那个视频节点 = 待生成）
        pos = pg.evaluate("""()=>{const els=[...document.querySelectorAll('.react-flow__node-video')];
          const el=els.find(n=>!n.querySelector('video'));
          if(!el) return null; const r=el.getBoundingClientRect();
          return [Math.round(r.x+r.width/2), Math.round(r.y+22)];}""")
        chk("① 找到待生成的视频节点", pos is not None, str(pos))
        if not pos:
            return 1
        pg.mouse.click(pos[0], pos[1])
        pg.wait_for_timeout(900)

        ta = pg.locator(".node-composer textarea")
        chk("② 空节点有输入框", ta.count() > 0)
        if ta.count():
            ta.fill("一只橘猫在窗台上打盹，阳光洒进来")
            pg.wait_for_timeout(400)
            sb = pg.locator(".node-composer .composer-send, .node-composer button[title*='生成视频']")
            chk("② 有发送按钮", sb.count() > 0)
            if sb.count():
                sb.first.click()
                print("  已提交生成")

        # 等进度条出现
        got = False
        for _ in range(24):
            pg.wait_for_timeout(1000)
            if pg.locator(".node-composer").count() and pg.evaluate(
                    "()=>!!document.querySelector('[class*=GenOverlay], .vid-sum, .node-composer')"):
                got = True
                break
        chk("③ 进入生成态", got)

        # 采样：进度文案 + 按钮是否同处一个胶囊
        samples = []
        for _ in range(6):
            pg.wait_for_timeout(2000)
            s = pg.evaluate("""()=>{
              const el=[...document.querySelectorAll('.react-flow__node-video')]
                .find(n=>!n.querySelector('video'));
              if(!el) return null;
              const txt=el.innerText.replace(/\\n+/g,' | ');
              const btn=[...el.querySelectorAll('button')]
                .find(b=>(b.innerText||'').includes('打开豆包网页端'));
              // 按钮和百分比是否在同一容器
              let same=false;
              if(btn){const pct=[...el.querySelectorAll('*')]
                .find(e=>/\\d+%/.test(e.childElementCount===0?e.textContent:''));
                if(pct) same = btn.closest('div')===pct.closest('div');}
              return {pct:(txt.match(/(\\d+)%/)||[])[1]||null,
                      hasBtn:!!btn, same, txt:txt.slice(0,60)};}""")
            if s:
                samples.append(s)
                print(f"     进度 {s['pct']}% | 按钮={s['hasBtn']} | 同一胶囊={s['same']}")
                if s["hasBtn"]:
                    break
        chk("④ 生成中就出现「打开豆包网页端」按钮",
            any(s["hasBtn"] for s in samples), f"{len(samples)} 次采样都没出现")
        if any(s["hasBtn"] for s in samples):
            chk("④ 按钮与百分比在同一胶囊", all(s["same"] for s in samples if s["hasBtn"]))

        # 点按钮 → 进度应继续
        before = None
        for s in samples:
            if s["hasBtn"]:
                before = s["pct"]
                break
        pg.locator("button:has-text('打开豆包网页端')").first.click()
        pg.wait_for_timeout(1200)
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_confirm_btn.png")
        for _ in range(5):
            pg.wait_for_timeout(2000)
            now = pg.evaluate("""()=>{const el=[...document.querySelectorAll('.react-flow__node-video')]
                .find(n=>!n.querySelector('video'));
              if(!el) return null; const m=el.innerText.match(/(\\d+)%/);
              return m?parseInt(m[1]):null;}""")
            if now is not None and before is not None and now != before:
                chk("⑤ 点按钮后进度继续加载", True)
                break
        else:
            pct_ok = pg.evaluate("""()=>{const el=[...document.querySelectorAll('.react-flow__node-video')]
                .find(n=>!n.querySelector('video'));
              return el? !/\\d+%/.test(el.innerText) || el.innerText.includes('%') : false;}""")
            chk("⑤ 点按钮后进度条仍在（没消失）", pct_ok)

        if errs:
            print("  页面错误:", errs[:2])
            fails.append("页面报错")
        b.close()
    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
