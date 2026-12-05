# -*- coding: utf-8 -*-
"""验证主界面删除项目弹的是自定义弹窗（用户 2026-10-18）。

原问题：弹的是浏览器原生 confirm() —— 标题栏带「127.0.0.1:8100 显示」、
按钮顺序是「确定 / 取消」，和 LibTV 的「取消 / 确认」相反。
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    # 造一个专门用来测删除的画布
    cv = c.post(BASE + "/api/canvases", json={"name": "__待删除测试__", "ratio": "16:9"}).json()
    cid = cv["id"]
    fails = []

    def chk(n, ok, d=""):
        print(f"  {n} →", "✓" if ok else f"✗ {d}")
        if not ok:
            fails.append(n)

    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=2)
            native = []
            pg.on("dialog", lambda d: (native.append(d.message), d.dismiss()))
            pg.goto(f"{BASE}/index.html?v={int(time.time())}")
            pg.wait_for_timeout(500)
            pg.goto(f"{BASE}/#/")
            pg.wait_for_timeout(2500)
            # 切到 libtv 深色主题（项目默认），截图才和用户看到的一致
            pg.evaluate("()=>document.documentElement.setAttribute('data-theme','libtv')")
            pg.wait_for_timeout(400)

            # 找到目标卡片上的删除按钮
            pos = pg.evaluate("""() => {
              const el = [...document.querySelectorAll('*')]
                .find((e) => e.children.length === 0
                       && e.textContent.trim() === '__待删除测试__');
              if (!el) return null;
              let n = el;
              for (let i = 0; i < 6 && n; i++) {
                const btn = n.querySelector("button[title='删除']");
                if (btn) { const r = btn.getBoundingClientRect();
                  return [Math.round(r.x + r.width / 2), Math.round(r.y + r.height / 2)]; }
                n = n.parentElement;
              }
              return null;
            }""")
            chk("① 找到删除按钮", pos is not None, str(pos))
            if pos:
                pg.mouse.click(pos[0], pos[1])
                pg.wait_for_timeout(900)

            chk("② 未弹原生 confirm", len(native) == 0, f"弹了: {native}")
            vis = pg.locator(".cd-card").count() > 0
            chk("③ 自定义弹窗出现", vis)
            if vis:
                title = pg.locator(".cd-title").inner_text()
                msg = pg.locator(".cd-msg").inner_text()
                btns = pg.evaluate(
                    "()=>[...document.querySelectorAll('.cd-btn')].map(b=>b.textContent.trim())")
                print(f"     标题: {title}")
                print(f"     正文: {msg}")
                print(f"     按钮: {btns}")
                chk("③ 标题为「删除项目」", title == "删除项目", title)
                chk("③ 正文含项目名", "__待删除测试__" in msg, msg)
                chk("③ 按钮顺序 取消/确认", btns == ["取消", "确认"], str(btns))
                pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_delete_dialog.png")

                # 取消 → 不删
                pg.locator(".cd-btn").first.click()
                pg.wait_for_timeout(700)
                chk("④ 取消后弹窗关闭", pg.locator(".cd-card").count() == 0)
                still = pg.evaluate("()=>document.body.innerText.includes('__待删除测试__')")
                chk("④ 取消后项目仍在", still)

            # ⑤ 重命名 → 输入模式弹窗（非原生 prompt）
            rpos = pg.evaluate("""() => {
              // ⚠️ 按钮和标题是**兄弟节点**，不在标题的祖先链里 ——
              //   只能从标题的**父容器**里找（往上最多 4 层）。
              const el = [...document.querySelectorAll('*')]
                .find((e) => e.children.length === 0
                       && e.textContent.trim() === '__待删除测试__');
              if (!el) return null;
              let n = el.parentElement;
              for (let i = 0; i < 4 && n; i++) {
                const btn = n.querySelector("button[title='重命名']");
                if (btn) { const r = btn.getBoundingClientRect();
                  return [Math.round(r.x + r.width / 2), Math.round(r.y + r.height / 2)]; }
                n = n.parentElement;
              }
              return null;
            }""")
            if rpos:
                pg.mouse.click(rpos[0], rpos[1])
                pg.wait_for_timeout(800)
                has_input = pg.locator(".cd-input").count() > 0
                chk("⑤ 重命名弹窗含输入框", has_input)
                if not has_input:
                    # 诊断：弹窗开没开？标题是什么？
                    print("     弹窗数:", pg.locator(".cd-card").count(),
                          "| 标题:", (pg.locator(".cd-title").inner_text()
                                      if pg.locator(".cd-title").count() else "(无)"))
                chk("⑤ 未弹原生 prompt", len(native) == 0, f"弹了: {native}")
                if has_input:
                    pg.fill(".cd-input", "__改名后__")
                    pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_rename_dialog.png")
                    pg.locator(".cd-btn-primary").click()
                    pg.wait_for_timeout(1200)
                    renamed = pg.evaluate(
                        "()=>document.body.innerText.includes('__改名后__')")
                    chk("⑤ 重命名生效", renamed)
            else:
                print("     （未找到重命名按钮，跳过输入模式测试）")
        print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
        return 0 if not fails else 1
    finally:
        try:
            c.delete(f"{BASE}/api/canvases/{cid}")
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
