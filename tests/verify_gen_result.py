# -*- coding: utf-8 -*-
"""验证刚生成的视频在新画布上的表现（用户 2026-10-18）。"""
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
        pg.wait_for_timeout(5000)

        # 视频是否真的加载出来
        st = pg.evaluate("""()=>{const v=document.querySelector('.node-media-vid video');
          if(!v) return null;
          return {src:(v.currentSrc||v.src||'').slice(-20), w:v.videoWidth, h:v.videoHeight,
                  dur:Math.round(v.duration||0), ready:v.readyState};}""")
        print("     视频状态:", st)
        chk("① 视频已加载", bool(st) and st["ready"] >= 2 and st["w"] > 0, str(st))
        chk("① 视频时长 > 0", bool(st) and st["dur"] > 0, str(st))

        # 连线是否渲染
        chk("② 文本→视频连线存在", pg.locator(".react-flow__edge").count() >= 1)

        # 点视频画面 → 上方工具条出、下方对话栏不出
        vp = pg.evaluate("""()=>{const el=[...document.querySelectorAll('.react-flow__node')]
            .find(n=>n.querySelector('video'));
          if(!el) return null; const r=el.getBoundingClientRect();
          return [Math.round(r.x+r.width/2), Math.round(r.y+r.height/2)];}""")
        if vp:
            pg.mouse.click(vp[0], vp[1])
            pg.wait_for_timeout(1600)
            chk("③ 点画面后节点被选中", pg.evaluate(
                "()=>document.querySelector('.react-flow__node.selected')!==null"))
            r = pg.evaluate("""()=>{const el=[...document.querySelectorAll('.react-flow__node')]
                .find(n=>n.querySelector('video'));
              return {top:!!el.querySelector('.img-toolbar'),
                      bottom:!!el.querySelector('.node-composer')};}""")
            print("     工具条:", r)
            chk("③ 显示上方工具条", r["top"])
            chk("③ 不显示下方对话栏", not r["bottom"])
            tools = pg.evaluate("""()=>{const t=document.querySelector('.img-toolbar');
              return t?t.innerText.replace(/\\n+/g,' | ').slice(0,80):null;}""")
            print("     工具条内容:", tools)

            # 播放控件仍可用
            pg.mouse.move(vp[0], vp[1])
            pg.wait_for_timeout(700)
            hit = pg.evaluate("""()=>{const btn=document.querySelector('.vid-hover-ui .vid-btn');
              if(!btn) return null; const r=btn.getBoundingClientRect();
              const el=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
              return el===btn||btn.contains(el);}""")
            chk("④ 播放按钮可命中", hit is True, str(hit))

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_gen_result.png")
        if errs:
            print("  页面错误:", errs[:2])
            fails.append("页面报错")
        b.close()
    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
