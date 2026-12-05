# -*- coding: utf-8 -*-
"""验证系统剪贴板粘贴（用户 2026-10-18）。

浏览器只在**真实 paste 事件**里交出剪贴板内容，所以测试要走
`navigator.clipboard.write*` + 真实 Ctrl+V；直接调 clipboard.read 会被权限拦。

场景：
  ① 剪贴板是**文本** → 画布上出现文本节点，内容 == 剪贴板文字
  ② 剪贴板是**图片** → 画布上出现图片节点，且素材库多出一张图
  ③ 在输入框里粘贴 → **不该**造节点（留给输入框自己处理）

⚠️ 内部剪贴板（Ctrl+C 复制的节点）会**优先于**系统剪贴板（那是用户显式复制的），
   所以每次测系统剪贴板前先用一次真 Ctrl+C → Ctrl+V 把内部那份消耗掉。
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "3a0888c3b030"
MARK = "剪贴板测试文本ABC987"
fails = []

PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAFElEQVR42mP8z8DAwMDAxMDAw"
    "MAAAA4AAwHwYjsAAAAASUVORK5CYII="
)
WRITE_TXT = "(t) => navigator.clipboard.writeText(t)"
WRITE_PNG = """async (b64) => {
  const bin = atob(b64); const u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  const f = new File([u8], 'clip.png', {type: 'image/png'});
  await navigator.clipboard.write([new ClipboardItem({'image/png': f})]);
}"""


def chk(n, ok, d=""):
    print(f"  {n} →", "✓" if ok else f"✗ {d}")
    if not ok:
        fails.append(n)


def drain_internal(pg):
    """消耗内部剪贴板：真 Ctrl+C → 真 Ctrl+V。

    ⚠️ 不能用固定坐标点画布空白：节点可能正好挡住（实测被 video 节点的
    `node-empty` 拦住 → Playwright 一直重试到超时）。
    ✅ 改成只按键盘：Ctrl+C 复制节点后 Ctrl+V 直接贴，
    不需要鼠标点画布 → 焦点在哪都不影响。
    """
    # ⚠️ 不能用 click()：节点可能在视口外（实测报 "outside of the viewport"）。
    # ✅ 用 JS 触发选中：直接给节点加 selected class 不行（React 受控），
    #    改用 dispatchEvent 派发真实鼠标序列 → React Flow 能收到。
    pg.evaluate("""() => {
      const n = document.querySelector('.react-flow__node');
      if (!n) return;
      for (const t of ['pointerdown','mousedown','pointerup','mouseup','click']) {
        n.dispatchEvent(new MouseEvent(t, {bubbles:true, cancelable:true, clientX:400, clientY:300}));
      }
    }""")
    time.sleep(0.6)
    pg.keyboard.press("Control+C")
    time.sleep(0.8)
    pg.keyboard.press("Escape")      # 取消选中，避免又触发复制
    time.sleep(0.3)
    pg.keyboard.press("Control+V")
    time.sleep(1.4)


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    imgs0 = len([f for f in c.get(BASE + "/api/files").json()["files"]
                 if f.get("kind") == "image"])
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(permissions=["clipboard-read", "clipboard-write"])
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
        pg.goto(f"{BASE}/index.html?v={int(time.time())}")
        pg.wait_for_timeout(500)
        pg.goto(f"{BASE}/#/c/{CANVAS}")
        pg.wait_for_selector(".react-flow", timeout=30000)
        pg.wait_for_timeout(4500)

        # ① 文本
        drain_internal(pg)
        n0 = pg.locator(".react-flow__node").count()
        pg.evaluate(WRITE_TXT, MARK)
        time.sleep(400)
        pg.keyboard.press("Control+V")
        pg.wait_for_timeout(1800)
        n1 = pg.locator(".react-flow__node").count()
        chk("① 粘贴文本后多一个节点", n1 == n0 + 1, f"{n0} → {n1}")
        chk("① 文本节点内容 == 剪贴板", pg.evaluate(
            "(m)=>[...document.querySelectorAll('.react-flow__node')]"
            ".some(n=>n.innerText.includes(m))", MARK))

        # ② 图片
        drain_internal(pg)
        n2 = pg.locator(".react-flow__node").count()
        pg.evaluate(WRITE_PNG, PNG_B64)
        time.sleep(500)
        pg.keyboard.press("Control+V")
        pg.wait_for_timeout(2800)
        n3 = pg.locator(".react-flow__node").count()
        chk("② 粘贴图片后多一个节点", n3 == n2 + 1, f"{n2} → {n3}")
        chk("② 出现图片节点", pg.evaluate(
            "()=>[...document.querySelectorAll('.react-flow__node')]"
            ".filter(n=>n.querySelector('img')).length") >= 1)
        imgs1 = len([f for f in c.get(BASE + "/api/files").json()["files"]
                      if f.get("kind") == "image"])
        chk("② 素材库新增图片", imgs1 > imgs0, f"{imgs0} → {imgs1}")

        # ③ 输入框内粘贴不造节点
        ta = pg.locator(".node-composer textarea")
        if ta.count():
            drain_internal(pg)
            n4 = pg.locator(".react-flow__node").count()
            ta.first.click()
            pg.keyboard.press("Control+A")
            pg.evaluate(WRITE_TXT, "输入框内粘贴测试")
            time.sleep(400)
            pg.keyboard.press("Control+V")
            pg.wait_for_timeout(1200)
            got = pg.locator(".react-flow__node").count()
            chk("③ 输入框内粘贴不造节点", got == n4, f"{n4} → {got}")
        else:
            print("     （无输入框，跳过 ③）")

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_paste.png")
        if errs:
            print("  页面错误:", errs[:2])
            fails.append("页面报错")
        b.close()
    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
