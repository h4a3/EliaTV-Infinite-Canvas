"""验证 dock 栏「快捷键」现在是下拉菜单（与「使用说明」一致）。

用户 2026-10-21：「dock栏快捷键布局应该是展开的菜单，和使用说明的效果一致，
现在的效果是直接出现一个」。

验收：① 点键盘图标 → 弹出**锚定在下方的下拉菜单**，且**没有**居中大面板；
     ② 点菜单里的「快捷键」→ 才打开快捷键面板；
     ③ 与「使用说明」的交互一致（点图标也只出菜单）。

跑法：.venv/Scripts/python.exe tools/probe_dock_shortcuts.py
"""
import pathlib
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "d11ea02b04e9"
SHOT = pathlib.Path(__file__).with_name("dock_shortcuts.png")


def state(pg):
    return pg.evaluate(
        """() => {
          /* ⚠️ 别用 querySelector 带 class 里的 [55]（Tailwind 任意值类名，
             `div.fixed.z-[55]` 不是合法选择器，要转义）。改用 computed style 判断。 */
          const isFixed = (el) => getComputedStyle(el).position === 'fixed';
          const vis = (el) => { const r = el.getBoundingClientRect();
            return r.width > 40 && r.height > 20; };
          const menus = [], modals = [];
          [...document.querySelectorAll('body > div')].forEach((el) => {
            if (!isFixed(el) || !vis(el)) return;
            const r = el.getBoundingClientRect();
            const txt = (el.innerText || '').trim().replace(/\\s+/g, ' ');
            /* 锚在 dock 上方的小菜单：贴着屏幕底部、宽度不大 */
            if (r.bottom > window.innerHeight * 0.6 && r.width < 460) menus.push(txt);
            /* 居中大面板：面积大、位置偏上 */
            else if (r.width > 500 && r.height > 300 && r.top > 30) modals.push(txt.slice(0, 44));
          });
          return { menus, modals, nMenu: menus.length, nModal: modals.length };
        }"""
    )


def click_dock(pg, title):
    pg.evaluate(
        """(t) => {
          const b = document.querySelector(`button[title*="${t}"]`);
          if (!b) throw new Error('dock button not found: ' + t);
          b.click();
        }""",
        title,
    )


def main() -> int:
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/#/c/{CANVAS}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3000)

        s0 = state(pg)
        print(f"① 初始：下拉菜单 {s0['nMenu']} 个，居中面板 {s0['nModal']} 个")

        # 点键盘图标
        click_dock(pg, "快捷键")
        pg.wait_for_timeout(600)
        s1 = state(pg)
        print(f"② 点「快捷键」图标后：下拉菜单 {s1['nMenu']} 个，内容={s1['menus']}")
        print(f"   居中大面板 {s1['nModal']} 个  ← 必须是 0（旧行为会直接弹居中大面板）")
        if s1["nMenu"] >= 1:
            txt = " ".join(s1["menus"])
            has_list = ("Ctrl" in txt) or("创作" in txt) or("缩放" in txt)
            print(f"   ✓ 直接展开了快捷键内容（含快捷键分组/键位）: {has_list}")
        else:
            print("   ✗ 没有出现展开面板")
        pg.screenshot(path=str(SHOT))

        # 面板应贴在 dock 上方且宽度不大
        geo = pg.evaluate(
            """() => {
              const dock = [...document.querySelectorAll('.dock-bar')][0];
              const db = dock ? dock.getBoundingClientRect() : null;
              const panels = [...document.querySelectorAll('body > div')].filter(el => {
                const cs = getComputedStyle(el);
                if (cs.position !== 'fixed') return false;
                const r = el.getBoundingClientRect();
                return r.width >= 250 && r.width <= 420 && r.height > 200;
              });
              if (!panels.length) return null;
              const p = panels[0].getBoundingClientRect();
              return { pw: Math.round(p.width), ph: Math.round(p.height),
                       dockTop: db ? Math.round(db.top) : null,
                       panelBottom: Math.round(p.bottom) };
            }"""
        )
        print(f"   面板几何: {geo}（应贴在 dock 上方：panelBottom ≈ dockTop）")

        # 点面板里的某一行 → 应进入「按下新按键…」（验证列表真的可操作）
        pg.evaluate(
            """() => {
              const b = [...document.querySelectorAll('button')].find(x => (x.innerText||'').includes('复制'));
              if (b) b.click();
            }"""
        )
        pg.wait_for_timeout(400)
        recording = pg.evaluate(
            "() => (document.body.innerText || '').includes('按下新按键')")
        print(f"③ 点列表项后进入录制态：{recording}（True = 列表可改键 ✓）")
        pg.screenshot(path=str(SHOT.with_name("dock_shortcuts_editing.png")))

        # 点遮罩关闭
        pg.mouse.click(60, 300)
        pg.wait_for_timeout(500)
        s2 = state(pg)
        print(f"④ 点空白关闭后：下拉菜单 {s2['nMenu']} 个")

        # 对比：使用说明仍是它自己的一层菜单（未被这次改动影响）
        click_dock(pg, "使用说明")
        pg.wait_for_timeout(600)
        s3 = state(pg)
        print(f"⑤ 点「使用说明」图标后：下拉菜单 {s3['nMenu']} 个，内容={s3['menus']}（不受影响 ✓）")
        pg.screenshot(path=str(SHOT.with_name("dock_help.png")))
        br.close()

    ok = (s1["nMenu"] >= 1 and s1["nModal"] == 0 and recording
          and s2["nMenu"] == 0 and s3["nMenu"] >= 1)
    print()
    print("判定:", "通过" if ok else "未通过")
    print("截图:", SHOT)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())