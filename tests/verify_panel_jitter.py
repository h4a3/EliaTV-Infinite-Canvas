# -*- coding: utf-8 -*-
"""弹层**抖动回归测试**（用户 2026-10-18：「展开过程会抖动再停止」）。

⚠️ 这个 bug 极易复发：只要有人把垂直定位从 CSS `bottom` 改回 JS 算 `top`，
   就会重现（面板高度/top 逐帧漂移）。所以固化成测试。

判据：**`offsetTop` / `offsetHeight` 在整个打开过程中只能各有一个取值**
   —— 这两个属性不含 CSS transform，所以能干净地反映「真实定位有没有变」。
   （`getBoundingClientRect()` 会被 scaleY 动画影响，不能用来判抖动。）
   注意：动画本身是**期望**的，只是不该让**布局**抖。

用法：.venv/Scripts/python.exe tests/verify_panel_jitter.py
"""
import time
import sys

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

# (显示名, 按钮 title 片段) —— 三个锚点弹层都要测
PANELS = [
    ("＋ 附件", "添加图片附件"),
    ("模型", "选择模型"),
    ("Skill", "选择 Skill"),
]

SAMPLER = """
() => {
  window.__tr = [];
  const t0 = performance.now();
  const t = setInterval(() => {
    const el = document.querySelector('.mp-panel');
    if (!el || getComputedStyle(el).visibility === 'hidden') return;
    window.__tr.push({
      ms: Math.round(performance.now() - t0),
      top: Math.round(el.offsetTop),
      h: Math.round(el.offsetHeight),
    });
  }, 8);
  setTimeout(() => clearInterval(t), 1000);
}
"""


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_jitter", "ratio": "16:9"}).json()
    cid = cv["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": [], "edges": [],
        "viewport": {"x": 560, "y": 450, "zoom": 0.85}, "baseRevision": 0,
    }).raise_for_status()
    fails = []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1400, "height": 900})
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
            pg.goto(f"{BASE}/index.html?v={int(time.time())}")
            time.sleep(0.4)
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".react-flow", timeout=30000)
            time.sleep(4.0)
            pg.locator("[title='打开 AI 对话栏']").first.click()
            time.sleep(1.5)

            for label, title in PANELS:
                btn = pg.locator(f"[title*='{title}']").first
                if btn.count() == 0:
                    print(f"  {label}: 按钮不存在")
                    fails.append(label)
                    continue
                pg.evaluate(SAMPLER)
                btn.click()
                time.sleep(1.2)
                tr = pg.evaluate("() => window.__tr")
                if not tr:
                    print(f"  {label}: 面板没出现")
                    fails.append(label)
                    continue
                tops = sorted({x["top"] for x in tr})
                hs = sorted({x["h"] for x in tr})
                stable = len(tops) == 1 and len(hs) == 1
                print(f"  {label}: {len(tr)} 帧 | offsetTop {tops} | offsetHeight {hs} →",
                      "✓ 无抖动" if stable else "✗ 布局在抖")
                if not stable:
                    fails.append(label)
                btn.click()   # 收起
                time.sleep(0.5)

            print("页面错误:", errs[:2])
            if errs:
                fails.append("页面报错: " + errs[0])
            b.close()
    finally:
        c.delete(f"{BASE}/api/canvases/{cid}")
    if fails:
        print("\n❌ 失败: " + "; ".join(fails))
        return 1
    print("\n✅ 全部通过（三个面板展开过程均无位置抖动）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
