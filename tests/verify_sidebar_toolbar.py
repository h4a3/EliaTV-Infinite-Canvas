# -*- coding: utf-8 -*-
"""AI 对话栏底栏：文字按钮 = 模型选择，Sparkles 按钮 = 选择 Skill。

断言：
  1. 底栏不再是「全能创作」，而是「模型选择」；点它弹出模型面板且**整块在视口内**。
  2. 选中模型后，按钮上直接显示模型名（不再是「模型选择」）。
  3. Sparkles 按钮 title 是「选择 Skill」，点它弹出 Skill 面板（含「创作入口」），
     同样整块在视口内。
  4. 点一条创作入口 → 输入框里出现【…】标签（看得见、能删）。
  5. 选完模型后真发一条，能收到回复（证明换按钮没把发送链路搞坏）。

⚠️ 点按钮一律用真实鼠标事件（pg.mouse.click），不用 el.click()。
"""
import json
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
ok = True


def check(name, cond, extra=""):
    global ok
    print(f"  {'✓' if cond else '✗'} {name}{(' — ' + str(extra)) if extra else ''}")
    if not cond:
        ok = False


def in_viewport(pg, sel):
    r = pg.evaluate("""(sel) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const b = el.getBoundingClientRect();
      return { l: b.left, t: b.top, r: b.right, bm: b.bottom,
               w: window.innerWidth, h: window.innerHeight };
    }""", sel)
    if not r:
        return False, None
    return (r["l"] >= 0 and r["t"] >= 0 and r["r"] <= r["w"] and r["bm"] <= r["h"]), r


def click_real(pg, el):
    b = el.bounding_box()
    pg.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)


def main():
    req = urllib.request.Request(BASE + "/api/canvases", method="POST",
                                 data=json.dumps({"name": "__diag_bar__"}).encode(),
                                 headers={"Content-Type": "application/json"})
    cid = json.loads(urllib.request.urlopen(req, timeout=15).read())["id"]
    print(f"临时画布 {cid}")

    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            pg.on("console", lambda m: print(f"    [console.{m.type}] {m.text}")
                  if m.type == "error" else None)
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.wait_for_timeout(3500)

            print("\n=== 打开 AI 对话栏 ===")
            click_real(pg, pg.query_selector("[data-ai-dock-btn]"))
            pg.wait_for_timeout(1400)

            print("\n=== 1/2. 模型选择（文字按钮）===")
            bar = pg.query_selector('textarea[placeholder^="开始你的创作"]')
            check("输入框存在", bool(bar))
            model_btn = pg.query_selector('button.ds-tool[title="选择模型"], '
                                          'button.ds-tool[title^="当前模型"]')
            check("模型选择按钮存在", bool(model_btn))
            txt = model_btn.inner_text().strip() if model_btn else ""
            check("按钮文字是「模型选择」而不是「全能创作」",
                  "模型选择" in txt and "全能创作" not in txt, txt)

            click_real(pg, model_btn)
            pg.wait_for_timeout(1500)
            panel = pg.query_selector(".mp-panel")
            check("模型面板已弹出", bool(panel))
            good, rect = in_viewport(pg, ".mp-panel")
            check("模型面板整块在视口内", good, rect)

            first = pg.query_selector(".mp-list .mp-item")
            picked = first.inner_text().split("\n")[0].strip() if first else ""
            if first:
                click_real(pg, first)
                pg.wait_for_timeout(900)
            after = pg.query_selector('button.ds-tool[title^="当前模型"]')
            after_txt = after.inner_text().strip() if after else ""
            check("选完模型后按钮显示模型名", bool(after_txt) and after_txt != "模型选择",
                  f"picked={picked} -> {after_txt}")

            print("\n=== 3/4. 选择 Skill（Sparkles 按钮）===")
            skill_btn = pg.query_selector('button.ds-tool[title="选择 Skill"]')
            check("Skill 按钮存在（title=选择 Skill）", bool(skill_btn))
            click_real(pg, skill_btn)
            pg.wait_for_timeout(1500)
            head = pg.query_selector(".mp-panel .mp-title")
            check("面板标题是「选择 Skill」",
                  bool(head) and head.inner_text().strip() == "选择 Skill",
                  head.inner_text().strip() if head else "")
            good, rect = in_viewport(pg, ".mp-panel")
            check("Skill 面板整块在视口内", good, rect)
            body = pg.inner_text(".mp-panel")
            check("面板含「创作入口」分区", "创作入口" in body)
            entry = pg.query_selector(".mp-list .mp-item")
            if entry:
                click_real(pg, entry)
                pg.wait_for_timeout(700)
            val = pg.input_value('textarea[placeholder^="开始你的创作"]')
            check("输入框写入了【…】标签", val.strip().startswith("【"), repr(val[:40]))

            print("\n=== 5. 选完模型后真发一条 ===")
            ta = pg.query_selector('textarea[placeholder^="开始你的创作"]')
            ta.click()
            ta.fill("只回复两个字：你好")
            pg.wait_for_timeout(200)
            pg.keyboard.press("Enter")
            got = ""
            for _ in range(45):
                pg.wait_for_timeout(1000)
                t = pg.inner_text("aside")
                if "⚠️" in t:
                    got = "⚠️" + t.split("⚠️")[-1][:120]
                    break
                if "tok/s" in t:
                    got = [l for l in t.split("\n") if "tok/s" in l][-1]
                    break
            check("收到回复（无报错）", bool(got) and "⚠️" not in got, got)
            b.close()
    finally:
        try:
            r = urllib.request.Request(f"{BASE}/api/canvases/{cid}", method="DELETE")
            urllib.request.urlopen(r, timeout=10)
            print(f"已清理临时画布 {cid}")
        except Exception as e:  # noqa: BLE001
            print(f"清理失败（请手动删 {cid}）: {e}")

    print("\n结果：" + ("全部通过" if ok else "有失败项"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
