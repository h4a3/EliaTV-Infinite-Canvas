# -*- coding: utf-8 -*-
"""验证：有数据的视频节点点一下就显示功能栏，且没有「查看/调整生成参数」按钮
   （用户 2026-10-18）

⚠️ 测的时候要点**节点标题栏**，别点视频画面 —— 画面上覆盖着播放控件
   （vid-hover-ui），点击会被它吃掉，节点选不中。
⚠️ `.react-flow.group-active .node-composer{display:none}` —— 框选分组态会
   压掉 composer，所以别用框选来"选中"节点。
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

# 取视频**画面**中心点（用户真实点击的位置）
CLICK_VIDEO = """
() => {
  const el = [...document.querySelectorAll('.react-flow__node-video')][0];
  if (!el) return null;
  const v = el.querySelector('video') || el;
  const r = v.getBoundingClientRect();
  return [Math.round(r.x + r.width / 2), Math.round(r.y + r.height / 2)];
}
"""

# 取节点标题栏中心点（不是视频画面）
CLICK_TITLE = """
() => {
  const el = [...document.querySelectorAll('.react-flow__node')]
    .find((n) => n.innerText.includes('有数据的视频'));
  if (!el) return null;
  const t = [...el.querySelectorAll('*')]
    .find((x) => x.textContent.trim() === '有数据的视频');
  const r = (t || el).getBoundingClientRect();
  return [Math.round(r.x + r.width / 2), Math.round(r.y + r.height / 2)];
}
"""


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    files = c.get(BASE + "/api/files").json().get("files", [])
    img = [f for f in files if f.get("kind") == "image"]
    fid = img[0]["id"] if img else ""
    cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_vid", "ratio": "16:9"}).json()
    cid = cv["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": [{"id": "v1", "type": "video", "position": {"x": -320, "y": -200},
                   "data": {"title": "有数据的视频", "fileId": fid, "content": "港口夕阳",
                            "meta": {"touched": True}, "width": 320, "height": 320}}],
        "edges": [], "viewport": {"x": 600, "y": 420, "zoom": 0.9}, "baseRevision": 0,
    }).raise_for_status()
    fails = []

    def chk(n, ok, d=""):
        print(f"  {n} →", "✓" if ok else f"✗ {d}")
        if not ok:
            fails.append(n)

    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=2)
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
            pg.goto(f"{BASE}/index.html?v={int(time.time())}")
            pg.wait_for_timeout(400)
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".react-flow", timeout=30000)
            pg.wait_for_timeout(4500)

            # ① 没有「查看 / 调整生成参数」按钮
            n = pg.locator("[title*='查看 / 调整生成参数']").count()
            chk("① 无「查看/调整生成参数」按钮", n == 0, f"仍有 {n} 个")

            # ② 点**视频画面**（用户真实操作）→ 功能栏出现
            # ⚠️⚠️ 必须点画面而不是标题栏！点画面之前**出不来**功能栏：
            #    `<video>` 元素会吞掉冒泡的 click（浏览器原生行为 ——
            #    点视频就是在控制播放），节点根本选不中。
            #    实测（用户画布上的真节点）：点画面 selected=False、点标题 True。
            #    ✅ 修法：`.node-media-vid > video { pointer-events: none }`
            tb = pg.evaluate(CLICK_VIDEO)
            if not tb:
                chk("② 找到视频节点", False)
            else:
                pg.mouse.click(tb[0], tb[1])
                pg.wait_for_timeout(1500)
                sel = pg.evaluate(
                    "()=>document.querySelector('.react-flow__node-video.selected')!==null")
                chk("② 点画面后节点被选中", sel, "selected=False")
                # ② 有数据时**只显示上方那排工具条**
                #   （用户 2026-10-18：「下方的这个对话栏不需要，只需要保留上方的」）
                top = pg.locator(".img-toolbar").count()
                chk("② 上方工具条显示", top > 0, f"img-toolbar={top}")
                top_text = pg.evaluate(
                    "()=>{const t=document.querySelector('.img-toolbar');"
                    "return t?t.innerText.replace(/\\n+/g,' | '):null;}")
                print("     上方工具条:", top_text)

                # ③ 下方那整块 composer **不显示**
                composer = pg.locator(".node-composer").count()
                chk("③ 下方对话栏不显示", composer == 0, f"node-composer={composer}")
                chk("③ 参数胶囊不显示", pg.locator(".vid-sum").count() == 0)
                chk("③ 输入框不显示", pg.locator(".node-composer textarea").count() == 0)
                pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_vid_toolbar.png")

            # ⑤ 播放控件仍可点（关掉 video 命中不能影响播放）
            pg.mouse.move(tb[0], tb[1])
            pg.wait_for_timeout(600)
            hit = pg.evaluate("""()=>{const b=document.querySelector('.vid-hover-ui .vid-btn');
              if(!b) return null; const r=b.getBoundingClientRect();
              const el=document.elementFromPoint(r.x+r.width/2, r.y+r.height/2);
              return el===b || b.contains(el);}""")
            chk("⑤ 播放按钮仍可命中", hit is True, str(hit))
            # ⚠️ 必须限定在**当前选中的节点**里查 video：画布上节点很多，
            #    `document.querySelector('video')` 会选到别的节点去 → 测出「没变化」的假失败。
            # ⚠️ 断言方向：视频节点是**悬停即自动播放**（onPointerEnter={playOnHover}），
            #    所以悬停后它本来就在播 → 点播放按钮 = **暂停**。
            #    断言「点后变成 paused」才对；断言「paused 翻转」会误报。
            VQ = ".react-flow__node-video.selected video"
            pg.evaluate("""()=>{const el=[...document.querySelectorAll('.react-flow__node-video')]
                .find(n=>n.className.includes('selected'));
              const b=el&&el.querySelector('.vid-hover-ui .vid-btn'); if(b) b.click();}""")
            pg.wait_for_timeout(900)
            after = pg.evaluate("(q)=>{const v=document.querySelector(q); return v?v.paused:null;}", VQ)
            chk("⑤ 播放按钮仍生效（点后暂停）", after is True, f"paused={after}")

            print("页面错误:", errs[:2])
            if errs:
                fails.append("报错: " + errs[0])
            b.close()
    finally:
        c.delete(f"{BASE}/api/canvases/{cid}")

    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
