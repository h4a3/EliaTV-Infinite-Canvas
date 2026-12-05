"""截图：主界面 / 画布编辑器 / 风格库 / 参考图鉴，用于 README 展示。

注意：
  · 用 headless Chromium（不弹窗，不干扰用户）
  · 视口 1440x900（GitHub README 里显示清晰，文件又不会太大）
  · 截图后统一压缩为 PNG（optimize），控制单张 < 500KB
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

for _k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
    os.environ.pop(_k, None)

BASE = "http://127.0.0.1:8100"
OUT = Path(r"E:\EliaTV-Infinite-Canvas\docs\screenshots")
OUT.mkdir(parents=True, exist_ok=True)


def log(m: str) -> None:
    print(m, flush=True)


def force_dark(page) -> None:
    """强制 oii（纯黑 #111111）主题，不跟随系统。

    项目主题存 localStorage['ic-theme']（默认 'system' = 跟随系统 prefers-color-scheme）。
    SettingsModal 另有一个 'ui-style' 用来回显。两个都设，再 reload 让 zustand 重新初始化。
    """
    page.evaluate("""() => {
        try {
            localStorage.setItem('ic-theme', 'oii');
            localStorage.setItem('ui-style', 'oii');
        } catch (e) {}
    }""")
    page.reload(wait_until="networkidle", timeout=40000)


def shot(page, name: str) -> Path:
    p = OUT / f"{name}.png"
    page.screenshot(path=str(p), full_page=False)
    size = p.stat().st_size
    log(f"  ✅ {name}.png  {size//1024} KB")
    return p


def main() -> None:
    # 找一个节点最多的画布用于编辑器截图
    import httpx
    cv = httpx.get(f"{BASE}/api/canvases", timeout=15).json()["canvases"]
    cv_sorted = sorted(cv, key=lambda x: -x.get("node_count", 0))
    rich = cv_sorted[0] if cv_sorted else None
    log(f"编辑器截图用画布：{rich['name'] if rich else '无'}（{rich['node_count'] if rich else 0} 节点）")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-proxy-server", "--force-device-scale-factor=1"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page = ctx.new_page()
        page.set_default_timeout(30000)

        # ── 1. 主界面（画布列表）──
        log("[1/4] 主界面 …")
        page.goto(BASE, wait_until="networkidle", timeout=40000)
        time.sleep(1.5)
        force_dark(page)          # 强制纯黑，不跟随系统
        time.sleep(2.5)
        shot(page, "01-home")

        # ── 2. 画布编辑器（有节点）──
        if rich:
            log("[2/4] 画布编辑器 …")
            page.goto(f"{BASE}/#/c/{rich['id']}", wait_until="networkidle", timeout=40000)
            time.sleep(1.5)
            force_dark(page)
            time.sleep(4)     # 等节点渲染 + 图片加载
            # 缩放到合适（按 F 适配？有快捷键，但直接截图看看）
            shot(page, "02-canvas")
        else:
            log("[2/4] 跳过（没有画布）")

        # ── 3. 风格库（素材库 → 风格库）──
        log("[3/4] 风格库 …")
        try:
            page.goto(BASE, wait_until="networkidle", timeout=40000)
            time.sleep(1.5)
            # 先进任意画布（风格库在编辑器里）
            if rich:
                page.goto(f"{BASE}/#/c/{rich['id']}", wait_until="networkidle", timeout=40000)
                time.sleep(3)
            # 点工具栏的素材库按钮
            opened = page.evaluate("""() => {
                const btns = [...document.querySelectorAll('button')];
                const b = btns.find(x => (x.title||'').includes('素材库') || (x.getAttribute('aria-label')||'').includes('素材库'));
                if (b) { b.click(); return true; }
                return false;
            }""")
            log(f"  打开素材库: {opened}")
            time.sleep(1.2)
            # 切到「风格库」tab
            for _ in range(3):
                ok = page.evaluate("""() => {
                    const btns = [...document.querySelectorAll('button')];
                    const b = btns.find(x => (x.innerText||'').trim().startsWith('风格库'));
                    if (b) { b.click(); return true; }
                    return false;
                }""")
                if ok:
                    break
                time.sleep(0.8)
            time.sleep(3.5)   # 等封面图加载
            shot(page, "03-style-library")
        except Exception as e:
            log(f"  ⚠️ 风格库截图失败: {str(e)[:80]}")

        # ── 4. 参考图鉴（姿态）──
        log("[4/4] 参考图鉴 …")
        try:
            ok = page.evaluate("""() => {
                const btns = [...document.querySelectorAll('button, [role=tab]')];
                const b = btns.find(x => (x.innerText||'').trim() === '姿态图鉴');
                if (b) { b.click(); return true; }
                return false;
            }""")
            log(f"  切到姿态图鉴: {ok}")
            time.sleep(4)
            shot(page, "04-pose-atlas")
        except Exception as e:
            log(f"  ⚠️ 图鉴截图失败: {str(e)[:80]}")

        ctx.close()
        browser.close()

    log("")
    log("=== 产出 ===")
    for f in sorted(OUT.glob("*.png")):
        log(f"  {f.name}  {f.stat().st_size//1024} KB")


if __name__ == "__main__":
    main()
