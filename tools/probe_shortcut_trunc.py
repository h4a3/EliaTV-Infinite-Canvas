"""检查快捷键面板的文字截断（用户 2026-10-21「太挤太小了跟Libtv对齐」）。

背景：面板改成 4 列并排后，如果列宽不够，`truncate` 会把标签砍成「合…」。
     这个脚本逐条对比「完整 label」与「DOM 里实际渲染的宽度是否放得下」。

跑法：.venv/Scripts/python.exe tools/probe_shortcut_trunc.py
"""
import pathlib
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "d11ea02b04e9"
SHOT = pathlib.Path(__file__).with_name("shortcuts_libtv.png")

CHECK = """
() => {
  const dock = document.querySelector('.dock-bar');
  const db = dock ? dock.getBoundingClientRect() : null;
  /* ⚠️ 不能只按「fixed + 够大」找面板 —— 会先撞上那层**全屏遮罩**
     （width==视口宽、height==视口高，left=0），它里面没有任何快捷键条目。
     判据改成「fixed 且宽度接近面板设定值、且里面能找到分组标题」。 */
  const panels = [...document.querySelectorAll('body > div')].filter(el => {
    const cs = getComputedStyle(el);
    if (cs.position !== 'fixed') return false;
    const r = el.getBoundingClientRect();
    const okSize = r.width >= 700 && r.width <= 2200
                   && r.height > 120 && r.height < window.innerHeight;
    if (!okSize) return false;
    // 必须含分组标题，否则是遮罩/其它层
    const t = (el.textContent || '');
    return ['创作', '缩放', '移动画布'].some(k => t.includes(k));
  });
  if (!panels.length) return null;
  const p = panels[0];
  const r = p.getBoundingClientRect();
  const rows = [...p.querySelectorAll('button')].map(b => {
    const span = b.querySelector('span');
    if (!span) return null;
    const full = (span.textContent || '').trim();
    /* 关键：scrollWidth > clientWidth 就是被截断了 */
    const truncated = span.scrollWidth > span.clientWidth + 1;
    return { full, truncated,
             need: span.scrollWidth, have: span.clientWidth };
  }).filter(Boolean);
  const grid = p.querySelector('.grid');
  const cs = grid ? getComputedStyle(grid) : null;
  const titles = [...p.querySelectorAll('div')].filter(d =>
    ['创作','缩放','移动画布','其他'].includes((d.textContent||'').trim()));
  const tops = new Set(titles.map(d => Math.round(d.getBoundingClientRect().top)));
  return {
    w: Math.round(r.width), h: Math.round(r.height),
    left: Math.round(r.left), right: Math.round(r.right),
    vw: window.innerWidth,
    dockTop: db ? Math.round(db.top) : null,
    panelBottom: Math.round(r.bottom),
    cols: cs ? cs.gridTemplateColumns.split(' ').length : 0,
    groups: titles.length, rows: tops.size,
    trunc: rows.filter(x => x.truncated),
    total: rows.length,
  };
}
"""


def main() -> int:
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/#/c/{CANVAS}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3000)
        pg.evaluate("() => { const b=document.querySelector('button[title*=\"快捷键\"]'); if(b) b.click(); }")
        pg.wait_for_timeout(900)
        r = pg.evaluate(CHECK)
        pg.screenshot(path=str(SHOT))
        br.close()

    if not r:
        print("!! 没找到快捷键面板")
        return 2
    print(f"面板 {r['w']}×{r['h']}，left={r['left']} right={r['right']}（视口宽 {r['vw']}）")
    print(f"分组 {r['groups']} 个 / {r['rows']} 行，grid 列数 {r['cols']}")
    print(f"贴 dock：panelBottom {r['panelBottom']} ≈ dockTop {r['dockTop']}")
    in_view = r["left"] >= 0 and r["right"] <= r["vw"]
    print(f"整体在视口内：{'是 ✓' if in_view else '否 ✗（贴边/溢出）'}")
    print()
    print(f"条目 {r['total']} 条，被截断 {len(r['trunc'])} 条")
    for t in r["trunc"]:
        print(f"  ✗ 「{t['full']}」需要 {t['need']}px，只有 {t['have']}px")
    ok = not r["trunc"] and r["cols"] == 4 and r["rows"] == 1 and in_view
    print()
    print("判定:", "通过" if ok else "未通过")
    print("截图:", SHOT)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())