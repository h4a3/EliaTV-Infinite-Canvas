# -*- coding: utf-8 -*-
"""小地图定位回归（用户 2026-10-18：「小地图展开的位置存在偏差」）。

判据：小地图要**水平居中于**它的按钮、**底边贴按钮上沿 8px**。

⚠️ 之前踩过的坑（别改回去）：
① 用 `el.offsetParent` 当包含块 —— 小地图改成 position:fixed 后它是 null，
   place() 会静默 return、坐标永远停在兜底值（left 12px、水平偏 76px）。
② 以为 fixed 会忽略 margin —— **不会**！React Flow 的 `.react-flow__minimap`
   自带 margin:15px，fixed 下照样参与 left/top 计算 → 必须内联 margin:0。
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"   # 用户真实画布（上面有那个有数据的视频节点）


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    ok = False
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1600, "height": 950}, device_scale_factor=2)
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
            pg.goto(f"{BASE}/index.html?v={int(time.time())}")
            pg.wait_for_timeout(500)
            pg.goto(f"{BASE}/#/c/{CANVAS}")
            pg.wait_for_selector(".react-flow", timeout=30000)
            pg.wait_for_timeout(4500)

            pg.locator("[title*='显示 / 隐藏小地图']").first.click()
            pg.wait_for_timeout(1600)

            m = pg.evaluate("""() => {
              const el = document.querySelector('.react-flow__minimap');
              const btn = [...document.querySelectorAll('button')]
                .find((b) => (b.title || '').includes('小地图'));
              if (!el || !btn) return null;
              const r = el.getBoundingClientRect(), k = btn.getBoundingClientRect();
              const cs = getComputedStyle(el);
              return {
                dcx: Math.round(Math.abs((r.x + r.width / 2) - (k.x + k.width / 2))),
                gapY: Math.round(k.y - r.bottom),
                margin: cs.margin, position: cs.position,
                visible: r.width > 0 && r.height > 0,
              };
            }""")
            if not m:
                print("  ✗ 没找到小地图或按钮")
                return 1
            print(f"  水平中心偏差 {m['dcx']}px | 垂直间距 {m['gapY']}px"
                  f" | position={m['position']} margin={m['margin']}")
            ok = m["dcx"] <= 2 and 4 <= m["gapY"] <= 14 and m["visible"]
            print("  →", "✓ 位置正确" if ok else "✗ 仍有偏差")
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_minimap_pos.png")
            if errs:
                print("  页面错误:", errs[:2])
                ok = False
            b.close()
    finally:
        pass
    print("\n" + ("✅ 通过" if ok else "❌ 失败"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
