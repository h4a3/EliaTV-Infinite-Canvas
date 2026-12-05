# -*- coding: utf-8 -*-
"""验证 AI 对话栏的 Dock 式开合（对齐 macOS Dock）。

需求：
  · 默认关闭 —— 进画布时不显示，只有点 Dock 上那个气泡按钮才打开
  · 打开后 Dock 上的气泡按钮「起飞」消失
  · 打开过程是从按钮位置弹出来的过渡动画（transform-origin = 按钮中心）
  · 只有「收起」，**没有关闭按钮**；收起 = 缩回 Dock，按钮重新落回来
  · 收起不是卸载 —— 面板状态留着

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。
"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

BTN = "[data-ai-dock-btn]"
SLOT = "[data-ai-dock-slot]"
PANEL = "aside[aria-hidden]"


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def probe(pg):
    """一次把按钮与面板的关键状态全捞出来"""
    return pg.evaluate("""([btnSel, panelSel]) => {
      const b = document.querySelector(btnSel)
      const p = document.querySelector(panelSel)
      const num = (el, f) => { try { return f(el) } catch (e) { return null } }
      const scaleOf = (el) => {
        const t = getComputedStyle(el).transform
        if (!t || t === 'none') return 1
        return new DOMMatrixReadOnly(t).a
      }
      return {
        btn: b ? {
          scale: scaleOf(b),
          opacity: Number(getComputedStyle(b).opacity),
          pointerEvents: getComputedStyle(b).pointerEvents,
          title: b.getAttribute('title'),
          icon: (b.querySelector('svg') || {}).getAttribute
                ? b.querySelector('svg').getAttribute('class') : '',
          cx: num(b, (e) => { const r = document.querySelector('[data-ai-dock-slot]').getBoundingClientRect();
                              return r.left + r.width / 2 }),
          cy: num(b, (e) => { const r = document.querySelector('[data-ai-dock-slot]').getBoundingClientRect();
                              return r.top + r.height / 2 }),
        } : null,
        panel: p ? {
          exists: true,
          ariaHidden: p.getAttribute('aria-hidden'),
          opacity: Number(getComputedStyle(p).opacity),
          visibility: getComputedStyle(p).visibility,
          pointerEvents: getComputedStyle(p).pointerEvents,
          scale: scaleOf(p),
          left: parseFloat(getComputedStyle(p).left),
          top: parseFloat(getComputedStyle(p).top),
          origin: getComputedStyle(p).transformOrigin,
          hasClose: [...p.querySelectorAll('button')]
            .some((x) => (x.getAttribute('title') || '').trim() === '关闭 AI 对话'),
          titles: [...p.querySelectorAll('button')]
            .map((x) => x.getAttribute('title')).filter(Boolean),
          tag: p.dataset.probeTag || '',
        } : { exists: false },
      }
    }""", [BTN, PANEL])


def main():
    cid = api("POST", "/api/canvases", {"name": "AI栏开合验证（可删）"})["id"]
    print(f"测试画布: {cid}")
    ok = True
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 940})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".react-flow__pane", timeout=20000)
        time.sleep(1.4)

        # ── 用例 1：默认关闭，Dock 气泡按钮在 ─────────────────────────
        st = probe(pg)
        closed = (st["panel"]["exists"] and st["panel"]["visibility"] == "hidden"
                  and st["panel"]["opacity"] == 0 and st["panel"]["ariaHidden"] == "true")
        btn_ready = abs(st["btn"]["scale"] - 1) < 0.02 and st["btn"]["pointerEvents"] != "none"
        bubble = "message-circle" in (st["btn"]["icon"] or "")
        print(f"用例1 默认关闭: 面板隐藏={'✓' if closed else '✗'}  "
              f"Dock 按钮可见可点={'✓' if btn_ready else '✗'}  气泡图标={'✓' if bubble else '✗ ' + str(st['btn']['icon'])}  "
              f"title={st['btn']['title']!r}")
        if not (closed and btn_ready and bubble):
            ok = False

        # 记一个标记：收起后如果标记还在 ⇒ 面板没被卸载（收起 ≠ 关闭）
        pg.evaluate("(s) => { const p = document.querySelector(s); if (p) p.dataset.probeTag = 'alive' }", PANEL)

        # ── 用例 1b：气泡按钮要和 Dock 胶囊分开（不在胶囊里，留一条缝）──
        sep = pg.evaluate("""(btnSel) => {
          const b = document.querySelector(btnSel)
          const addBtn = [...document.querySelectorAll('button')]
            .find((x) => (x.getAttribute('title') || '') === '添加节点')
          const pill = addBtn && addBtn.closest('div.rounded-2xl')
          if (!pill) return { ok: false, why: '找不到 Dock 胶囊' }
          const pr = pill.getBoundingClientRect(), br = b.getBoundingClientRect()
          return { ok: true, inside: pill.contains(b), gap: br.left - pr.right,
                   w: br.width, h: br.height,
                   pillCenter: (pr.left + pr.right) / 2, vw: window.innerWidth }
        }""", BTN)
        if not sep.get("ok"):
            print(f"用例1b 气泡按钮与 Dock 分离: ✗ {sep.get('why')}")
            ok = False
        else:
            separated = (not sep["inside"]) and 6 <= sep["gap"] <= 24
            # 分离之后 Dock 胶囊本身仍应精确居中（用 absolute 挂出去就是为了这个）
            center_off = abs(sep["pillCenter"] - sep["vw"] / 2)
            print(f"用例1b 气泡按钮与 Dock 分离: 在胶囊内={sep['inside']} 缝隙={sep['gap']:.1f}px "
                  f"按钮 {sep['w']:.0f}×{sep['h']:.0f}  "
                  f"{'✓ 独立且留缝' if separated else '✗ 没分开'}；"
                  f"Dock 胶囊居中偏差 {center_off:.1f}px "
                  f"{'✓' if center_off <= 1 else '✗ 被推歪了'}")
            if not separated or center_off > 1:
                ok = False

        btn_box = pg.evaluate("""(s) => { const r = document.querySelector(s).getBoundingClientRect()
            return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }""", SLOT)

        # ── 用例 2：点按钮 → 从按钮位置弹出来（动画进行中 scale 介于 0~1）──
        pg.mouse.click(btn_box["x"], btn_box["y"])
        time.sleep(0.16)   # 展开有 50ms 延迟，太早采样只会量到起始值 minScale
        mid = probe(pg)
        time.sleep(0.75)
        end = probe(pg)
        animating = 0.02 < mid["panel"]["scale"] < 0.99   # 处于 0~1 之间 = 动画进行中
        settled = abs(end["panel"]["scale"] - 1) < 0.02 and end["panel"]["opacity"] > 0.99
        visible = end["panel"]["visibility"] == "visible"
        print(f"用例2 打开动画: 160ms 时 scale={mid['panel']['scale']:.3f}（0<scale<1 = 正在弹出 ✓）"
              f" → 750ms 后 scale={end['panel']['scale']:.3f} opacity={end['panel']['opacity']:.2f} "
              f"visibility={end['panel']['visibility']}")
        if not (animating and settled and visible):
            ok = False

        # ── 用例 3：动画原点 = Dock 按钮中心 ──────────────────────────
        ox, oy = [float(v) for v in end["panel"]["origin"].replace("px", "").split()[:2]]
        want_x = btn_box["x"] - end["panel"]["left"]
        want_y = btn_box["y"] - end["panel"]["top"]
        near = abs(ox - want_x) <= 2 and abs(oy - want_y) <= 2
        print(f"用例3 动画原点: 实际({ox:.0f},{oy:.0f}) 期望({want_x:.0f},{want_y:.0f}) "
              f"{'✓ 正好是 Dock 按钮中心' if near else '✗ 不是按钮位置'}")
        if not near:
            ok = False

        # ── 用例 4：打开后 Dock 按钮起飞消失 ─────────────────────────
        gone = end["btn"]["scale"] < 0.05 and end["btn"]["pointerEvents"] == "none"
        print(f"用例4 打开后 Dock 按钮: scale={end['btn']['scale']:.3f} "
              f"pointerEvents={end['btn']['pointerEvents']}  {'✓ 已起飞消失' if gone else '✗ 还在'}")
        if not gone:
            ok = False

        # ── 用例 5：只有「收起」，没有「关闭」 ────────────────────────
        has_collapse = any("收起" in (t or "") for t in end["panel"]["titles"])
        print(f"用例5 面板按钮: 有收起={'✓' if has_collapse else '✗'}  "
              f"有关闭={'✗ 不该有' if end['panel']['hasClose'] else '✓ 没有（符合要求）'}")
        if end["panel"]["hasClose"] or not has_collapse:
            ok = False

        # ── 用例 6：收起 → 缩回 Dock，按钮落回来，且面板没被卸载 ──────
        # 必须用**真实鼠标点击**：JS 的 el.click() 直接派发 click，绕过了
        # pointerdown，测不出「pointerdown 里 preventDefault 把后续
        # mousedown/up/click 全吞掉 → 按钮永远点不动」这类 bug（踩过）。
        pg.evaluate("""() => {
          window.__btnClicks = 0
          document.addEventListener('click', (e) => {
            if (e.target.closest && e.target.closest('button')) window.__btnClicks++
          }, true)
        }""")
        cp = pg.evaluate("""(s) => {
          const p = document.querySelector(s)
          const b = [...p.querySelectorAll('button')]
            .find((x) => (x.getAttribute('title') || '').includes('收起'))
          const r = b.getBoundingClientRect()
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
        }""", PANEL)
        pg.mouse.click(cp["x"], cp["y"])
        hits = pg.evaluate("() => window.__btnClicks")
        time.sleep(0.1)
        mid2 = probe(pg)
        time.sleep(0.7)
        back = probe(pg)
        shrinking = 0.02 < mid2["panel"]["scale"] < 0.99   # 收缩动画进行中
        hidden = back["panel"]["visibility"] == "hidden" and back["panel"]["opacity"] == 0
        btn_back = abs(back["btn"]["scale"] - 1) < 0.05 and back["btn"]["pointerEvents"] != "none"
        alive = back["panel"]["tag"] == "alive"
        print(f"用例6 收起（真实鼠标点击，按钮收到 {hits} 次 click）: "
              f"100ms 时 scale={mid2['panel']['scale']:.3f}（0<scale<1 = 正在缩回 ✓）"
              f" → 最终 visibility={back['panel']['visibility']} opacity={back['panel']['opacity']:.2f} "
              f"按钮 scale={back['btn']['scale']:.2f}")
        print(f"      面板未被卸载（收起≠关闭）: {'✓ 状态还在' if alive else '✗ 被卸载了'}")
        if not (hits >= 1 and shrinking and hidden and btn_back and alive):
            ok = False

        # ── 用例 7：能再次打开 ───────────────────────────────────────
        pg.mouse.click(btn_box["x"], btn_box["y"])
        time.sleep(0.75)
        again = probe(pg)
        reopen = again["panel"]["visibility"] == "visible" and abs(again["panel"]["scale"] - 1) < 0.02
        print(f"用例7 再次打开: {'✓ 正常' if reopen else '✗ 打不开了'}")
        if not reopen:
            ok = False

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_ai_panel_open.png")
        app_errs = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app_errs else f"✗ 控制台报错: {app_errs[:3]}")
        if app_errs:
            ok = False
        browser.close()

    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
