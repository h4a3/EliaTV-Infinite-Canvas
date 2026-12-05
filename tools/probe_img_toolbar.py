"""验证两项改动（用户 2026-10-21）：

A. 图片节点功能栏：第一项=「替换图片」，且**不再有第二个替换图片入口**；
   节点下方**不再出现历史缩略图切换条**（点两张图来回切换那个功能）。
B. 快捷键 dock 面板：分组**横排**（grid 多列），不再是单列。

跑法：.venv/Scripts/python.exe tools/probe_img_toolbar.py
"""
import pathlib
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "153fdbe60cd2"     # 「图片生成」：1 个带图图片节点
SHOTS = pathlib.Path(__file__).parent


def main() -> int:
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/#/c/{CANVAS}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3200)

        # 选中图片节点（点卡片本体，避开功能条）
        pg.evaluate(
            """() => {
              const cards = [...document.querySelectorAll('.react-flow__node .canvas-node')];
              // 选带 img 的那个（图片节点）
              const c = cards.find(c => c.querySelector('img')) || cards[0];
              const r = c.getBoundingClientRect();
              const ev = (t) => c.dispatchEvent(new MouseEvent(t, {
                bubbles: true, cancelable: true,
                clientX: r.left + r.width / 2, clientY: r.top + 30,
                button: 0, buttons: t === 'mouseup' ? 0 : 1 }));
              ev('pointerdown'); ev('mousedown'); ev('mouseup'); ev('click');
            }"""
        )
        pg.wait_for_timeout(900)

        info = pg.evaluate(
            """() => {
              const bar = document.querySelector('.img-toolbar');
              if (!bar) return { noBar: true };
              const items = [...bar.querySelectorAll('button')].map(b => ({
                t: (b.getAttribute('title') || '').trim(),
                txt: (b.innerText || '').trim().replace(/\\s+/g, ' '),
              }));
              const r = bar.getBoundingClientRect();
              /* 节点下方是否还有历史缩略图条（可点切换的图片） */
              const thumbs = [...document.querySelectorAll(
                '.react-flow__node img[alt="历史图片"], .react-flow__node img[title="切换到这张图片"]')];
              return {
                n: items.length, items,
                first: items[0],
                barW: Math.round(r.width),
                histThumbs: thumbs.length,
              };
            }"""
        )
        if info.get("noBar"):
            print("!! 没找到图片功能条（节点可能没图）")
            br.close()
            return 2

        print("=== A. 图片节点功能栏 ===")
        print(f"功能栏宽 {info['barW']}px，共 {info['n']} 项")
        print(f"第一项：{info['first']['txt']}  (title={info['first']['t']})")
        first_ok = "替换图片" in info["first"]["txt"]
        print(f"  → 第一项是「替换图片」：{'是 ✓' if first_ok else '否 ✗'}")

        rep = [it for it in info["items"] if "替换图片" in it["txt"] or "替换图片" in it["t"]]
        print(f"  → 「替换图片」入口数量：{len(rep)}（应为 1，不能有两个）"
              f"{'✓' if len(rep) == 1 else ' ✗'}")
        redraw = [it for it in info["items"] if "局部重绘" in it["txt"]]
        print(f"  → 「局部重绘」残留：{len(redraw)}（应为 0）{'✓' if not redraw else ' ✗'}")
        print(f"  → 节点下方历史缩略图（可切换图片）：{info['histThumbs']}（应为 0）"
              f"{'✓' if info['histThumbs'] == 0 else ' ✗'}")
        pg.screenshot(path=str(SHOTS / "img_toolbar.png"))

        # B. 快捷键面板横排
        print()
        print("=== B. 快捷键面板分组排布 ===")
        pg.evaluate("""() => { const b=document.querySelector('button[title*="快捷键"]'); if(b) b.click(); }""")
        pg.wait_for_timeout(800)
        sc = pg.evaluate(
            """() => {
              const dock = document.querySelector('.dock-bar');
              const db = dock ? dock.getBoundingClientRect() : null;
              const panels = [...document.querySelectorAll('body > div')].filter(el => {
                const cs = getComputedStyle(el);
                if (cs.position !== 'fixed') return false;
                const r = el.getBoundingClientRect();
                return r.width >= 300 && r.width <= 1000 && r.height > 120
                       && r.bottom > window.innerHeight * 0.4;
              });
              if (!panels.length) return null;
              const p = panels[0];
              const r = p.getBoundingClientRect();
              /* 找分组容器的 grid 列数 */
              const grid = p.querySelector('.grid');
              const cs = grid ? getComputedStyle(grid) : null;
              /* 分组标题的横向分布：不同 top 行的数量 = 列数 */
              const titles = [...p.querySelectorAll('div')].filter(d =>
                ['创作','缩放','移动画布','其他'].includes((d.textContent||'').trim()));
              const tops = new Set(titles.map(d => Math.round(d.getBoundingClientRect().top)));
              return {
                w: Math.round(r.width), h: Math.round(r.height),
                dockTop: db ? Math.round(db.top) : null,
                panelBottom: Math.round(r.bottom),
                gridCols: cs ? cs.gridTemplateColumns.split(' ').length : 0,
                groups: titles.length, rows: tops.size,
              };
            }"""
        )
        print(f"面板：{sc}")
        if sc:
            print(f"  → 宽 {sc['w']}px，分组 {sc['groups']} 个分布在 {sc['rows']} 行"
                  f"，grid 列数 {sc['gridCols']}")
            print(f"  → 横排：{'是 ✓（多组在同一行）' if sc['rows'] < sc['groups'] else '否 ✗（仍是单列）'}")
            print(f"  → 贴dock：panelBottom {sc['panelBottom']} ≈ dockTop {sc['dockTop']}")
        pg.screenshot(path=str(SHOTS / "shortcuts_hgrid.png"))
        br.close()

    ok = first_ok and len(rep) == 1 and not redraw and info["histThumbs"] == 0 \
        and sc and sc["rows"] < sc["groups"]
    print()
    print("判定:", "通过" if ok else "未通过")
    print("截图:", SHOTS / "img_toolbar.png", "/", SHOTS / "shortcuts_hgrid.png")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())