# -*- coding: utf-8 -*-
"""验证「节点对齐 / 等距分布 / 自动整理 / 网格吸附 / 视频节点底部小字已删」。

对标 LibTV 的那批需求，逐条落到断言上：
  0) 左下角不再有「网格吸附」图形按钮
  1) 视频节点底部那行「豆包 Seedance x.x」小字已删除
  2) Ctrl/⌘ 逐个点选多个节点 → 选区上方浮出对齐工具条（以前这条路径没有任何 UI）
  3) 左/水平居中/右 + 顶/垂直居中/底 共 6 种对齐，几何关系必须成立
  4) 水平等距 / 垂直等距：相邻间距相等
  5) 一键自动整理：位置发生变化且互不重叠
  6) 画布网格吸附固定开启：拖动后落点必须是 GRID_SIZE 的整数倍

每种模式跑之前都用 API 把节点恢复成「散开」的初始布局并刷新页面 ——
对齐会把节点叠在一起，叠住之后就点不中后面的节点了，必须先复位。

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑（里面装了 playwright + chromium）。
"""
import json
import sys
import time
import urllib.error
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
GRID = 26   # 必须与 frontend/src/canvasLayout.ts 的 GRID_SIZE 保持一致

# ── 测试用节点：显式给 width/height，让对齐数学是确定的 ────────────────
SEED = [
    # id, type, x,   y,   w,   h
    ("a1", "text",   60,  80, 200, 100),
    ("a2", "text",  380, 380, 300, 160),
    ("a3", "text",  720, 180, 240, 120),
    ("a4", "text",  960, 700, 200, 140),
]
SIZES = {sid: (w, h) for sid, _t, _x, _y, w, h in SEED}
IDS = [s[0] for s in SEED]


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def create_canvas() -> str:
    return api("POST", "/api/canvases", {"name": "对齐吸附验证（可删）"})["id"]


def graph(cid: str):
    return api("GET", f"/api/canvases/{cid}/graph")


def reset_positions(cid: str):
    """把画布恢复成初始布局（对齐会把节点叠住，叠住后点不中下一个节点）。

    带 409 重试：页面自己的自动保存随时可能在跑，版本号会变。
    """
    nodes = [{
        "id": sid, "type": t,
        "position": {"x": x, "y": y},
        "data": {"title": sid, "content": f"{sid} 的内容",
                 "fileId": None, "meta": {}, "width": w, "height": h},
    } for sid, t, x, y, w, h in SEED]
    # 一个带 genModel 的视频节点：用来验证底部模型小字已被删掉
    nodes.append({
        "id": "v1", "type": "video",
        "position": {"x": 1250, "y": 60},
        "data": {"title": "v1", "content": "", "fileId": None,
                 "meta": {"genModel": "seedance_v2.0"}, "width": 320, "height": 320},
    })
    payload = {"nodes": nodes, "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
               "deletedNodeIds": [], "deletedEdgeIds": []}
    last = None
    for _ in range(6):
        try:
            api("PUT", f"/api/canvases/{cid}/graph",
                {**payload, "baseRevision": graph(cid)["revision"]})
            return
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 409:
                raise
            time.sleep(0.4)
    raise AssertionError(f"复位始终撞 409: {last}")


# ── 页面读取 / 操作工具 ────────────────────────────────────────────────
def dom_positions(pg):
    """读每个节点当前的 flow 坐标（React Flow 直接写在节点元素的 transform 上）"""
    return pg.evaluate("""() => {
      const out = {}
      document.querySelectorAll('.react-flow__node[data-id]').forEach((el) => {
        const m = new DOMMatrixReadOnly(getComputedStyle(el).transform)
        out[el.getAttribute('data-id')] = { x: m.m41, y: m.m42 }
      })
      return out
    }""")


def pick_point(pg, nid):
    """在节点矩形里找一个「确实落在该节点、且不是它自己的 composer 输入框」的点。

    选中的节点会在下方长出一条 composer（不占布局、纯绝对定位），
    它可能盖住下面那个节点的点击位置 —— 所以不能无脑点矩形中心。
    """
    return pg.evaluate("""(id) => {
      const el = document.querySelector(`.react-flow__node[data-id="${id}"]`)
      if (!el) return null
      const r = el.getBoundingClientRect()
      for (const fy of [0.18, 0.32, 0.46, 0.12, 0.6]) {
        for (const fx of [0.5, 0.25, 0.75, 0.12, 0.88]) {
          const x = r.x + r.width * fx
          const y = r.y + r.height * fy
          if (x < 2 || y < 2 || x > innerWidth - 2 || y > innerHeight - 2) continue
          const t = document.elementFromPoint(x, y)
          if (t && el.contains(t) && !t.closest('.node-composer')) return { x, y }
        }
      }
      return null
    }""", nid)


def has_visible_title(pg, title, exact=True):
    return pg.evaluate("""([title, exact]) => {
      return [...document.querySelectorAll('button, [role=button]')].some((b) => {
        const t = (b.getAttribute('title') || '').trim()
        const hit = exact ? t === title : t.includes(title)
        return hit && b.offsetParent !== null && b.getBoundingClientRect().width > 0
      })
    }""", [title, exact])


def click_title(pg, title):
    """用**真实鼠标点击**（不是 JS 的 el.click()）。

    el.click() 直接派发 click，绕过了 pointerdown —— 而「pointerdown 里
    preventDefault / setPointerCapture 把后续 mousedown/up/click 全吞掉」
    这类 bug 只有真实点击才测得出（这个项目已经踩过一次）。
    """
    loc = pg.evaluate("""(title) => {
      const vis = (b) => b.offsetParent !== null && b.getBoundingClientRect().width > 0
      const all = [...document.querySelectorAll('button, [role=button]')]
      const el = all.find((b) => (b.getAttribute('title') || '').trim() === title && vis(b))
        || all.find((b) => (b.getAttribute('title') || '').includes(title) && vis(b))
      if (!el) return null
      const r = el.getBoundingClientRect()
      return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
    }""", title)
    if not loc:
        raise AssertionError(f"找不到可见按钮: {title}")
    pg.mouse.click(loc["x"], loc["y"])
    time.sleep(0.5)


def clear_selection(pg):
    pg.keyboard.press("Escape")
    time.sleep(0.35)


def ctrl_click_nodes(pg, ids):
    """按住 Ctrl 逐个点选节点（React Flow 默认多选键 = Control）"""
    pg.keyboard.down("Control")
    try:
        for nid in ids:
            pt = pick_point(pg, nid)
            assert pt, f"找不到可点中 {nid} 的位置"
            pg.mouse.click(pt["x"], pt["y"])
            time.sleep(0.25)
    finally:
        pg.keyboard.up("Control")
    time.sleep(0.5)


def selected_count(pg):
    return pg.evaluate("""() => document.querySelectorAll('.react-flow__node.selected').length""")


def select_nodes(pg, ids, expect):
    """把 ids 全选上；没选满就补点一次，仍不达标直接抛错（附带页面现场信息）"""
    ctrl_click_nodes(pg, ids)
    n = selected_count(pg)
    if n < expect:
        # 补点：只点当前还没选中的
        missing = pg.evaluate("""() => [...document.querySelectorAll('.react-flow__node[data-id]')]
          .filter((el) => !el.classList.contains('selected'))
          .map((el) => el.getAttribute('data-id'))""")
        ctrl_click_nodes(pg, [m for m in missing if m in ids])
        n = selected_count(pg)
    if n < expect:
        raise AssertionError(
            f"多选失败: 选中 {n}/{expect}；"
            f"工具条={has_visible_title(pg, '左对齐')}；"
            f"页面按钮={pg.evaluate('() => [...document.querySelectorAll(`button`)].map(b => b.title).filter(Boolean).length')}")
    return n


# ── 几何断言 ───────────────────────────────────────────────────────────
def approx(a, b, tol=1.5):
    return abs(a - b) <= tol


def all_equal(vals, tol=1.5):
    return max(vals) - min(vals) <= tol


def check_align(mode, pos):
    """用种子里的 w/h 做几何判定 —— 对齐算法读的就是 data.width/height"""
    xs = [pos[i]["x"] for i in IDS]
    ys = [pos[i]["y"] for i in IDS]
    ws = [SIZES[i][0] for i in IDS]
    hs = [SIZES[i][1] for i in IDS]
    if mode == "left":
        return all_equal(xs), f"x={[round(v) for v in xs]}"
    if mode == "right":
        v = [x + w for x, w in zip(xs, ws)]
        return all_equal(v), f"x+w={[round(t) for t in v]}"
    if mode == "centerX":
        v = [x + w / 2 for x, w in zip(xs, ws)]
        return all_equal(v), f"中心x={[round(t) for t in v]}"
    if mode == "top":
        return all_equal(ys), f"y={[round(v) for v in ys]}"
    if mode == "bottom":
        v = [y + h for y, h in zip(ys, hs)]
        return all_equal(v), f"y+h={[round(t) for t in v]}"
    if mode == "centerY":
        v = [y + h / 2 for y, h in zip(ys, hs)]
        return all_equal(v), f"中心y={[round(t) for t in v]}"
    if mode == "distributeX":
        it = sorted(zip(xs, ws))
        g = [it[i + 1][0] - (it[i][0] + it[i][1]) for i in range(len(it) - 1)]
        return all_equal(g), f"水平间距={[round(t) for t in g]}"
    if mode == "distributeY":
        it = sorted(zip(ys, hs))
        g = [it[i + 1][0] - (it[i][0] + it[i][1]) for i in range(len(it) - 1)]
        return all_equal(g), f"垂直间距={[round(t) for t in g]}"
    raise ValueError(mode)


ALIGN_TITLES = [
    ("left", "左对齐"), ("centerX", "水平居中"), ("right", "右对齐"),
    ("top", "顶对齐"), ("centerY", "垂直居中"), ("bottom", "底对齐"),
    ("distributeX", "水平等距"), ("distributeY", "垂直等距"),
]


def main():
    cid = create_canvas()
    reset_positions(cid)
    print(f"测试画布: {cid}")
    ok = True

    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1600, "height": 1000})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))

        def load(first=False):
            if first:
                pg.goto(f"{BASE}/#/c/{cid}")
            else:
                pg.reload()
            pg.wait_for_selector(".react-flow__node[data-id='a1']", timeout=20000)
            time.sleep(1.1)

        def fresh():
            """复位到初始散开布局并重新加载页面（每种模式都从同一个起点开始）"""
            clear_selection(pg)
            time.sleep(1.6)          # 等页面自己的自动保存落库，别和复位打架
            reset_positions(cid)
            load()

        load(first=True)

        # ── 用例 0：左下角不再有「网格吸附」按钮 ──────────────────────
        gone = not has_visible_title(pg, "网格吸附", exact=False)
        print(f"用例0 左下角无网格吸附按钮: {'✓ 已移除' if gone else '✗ 还在'}")
        if not gone:
            ok = False

        # ── 用例 1：视频节点底部「豆包 Seedance …」小字已删 ───────────
        vtext = pg.evaluate("""() => {
          const el = document.querySelector('.react-flow__node[data-id="v1"]')
          return el ? (el.innerText || '') : '<节点未渲染>'
        }""")
        bad = "Seedance" in vtext
        print(f"用例1 视频节点底部模型小字: "
              f"{'✗ 仍然存在 → ' + vtext.strip()[:50] if bad else '✓ 已删除'}")
        if bad:
            ok = False

        # ── 用例 2：Ctrl 多选 → 浮出对齐工具条 ────────────────────────
        n_sel = select_nodes(pg, IDS, 4)
        bar = has_visible_title(pg, "左对齐") and has_visible_title(pg, "一键规整排布", exact=False)
        print(f"用例2 Ctrl 多选 {n_sel}/4 个 → 对齐工具条{'已浮出 ✓' if bar else '没出现 ✗'}")
        if n_sel < 2 or not bar:
            ok = False

        # ── 用例 3 & 4：8 种对齐 / 等距（每种都先复位再验证）───────────
        for mode, title in ALIGN_TITLES:
            fresh()
            select_nodes(pg, IDS, 4)
            before = dom_positions(pg)
            click_title(pg, title)
            after = dom_positions(pg)
            good, detail = check_align(mode, after)
            moved = sum(1 for i in IDS
                        if not (approx(before[i]["x"], after[i]["x"], 0.6)
                                and approx(before[i]["y"], after[i]["y"], 0.6)))
            tag = "用例4" if mode.startswith("distribute") else "用例3"
            print(f"{tag} {title:<5}: {'✓' if good else '✗'} 移动 {moved}/4  {detail}")
            if not good or moved == 0:
                ok = False

        # ── 用例 5：一键自动整理 ─────────────────────────────────────
        fresh()
        select_nodes(pg, IDS, 4)
        before = dom_positions(pg)
        click_title(pg, "一键规整排布")
        after = dom_positions(pg)
        moved = sum(1 for i in IDS
                    if not (approx(before[i]["x"], after[i]["x"], 0.6)
                            and approx(before[i]["y"], after[i]["y"], 0.6)))
        overlap = False
        for i in range(len(IDS)):
            for j in range(i + 1, len(IDS)):
                ax, ay = after[IDS[i]]["x"], after[IDS[i]]["y"]
                bx, by = after[IDS[j]]["x"], after[IDS[j]]["y"]
                aw, ah = SIZES[IDS[i]]
                bw, bh = SIZES[IDS[j]]
                if ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by:
                    overlap = True
        print(f"用例5 一键自动整理: 移动 {moved}/4，重叠={'有 ✗' if overlap else '无 ✓'}")
        if moved == 0 or overlap:
            ok = False

        # ── 用例 6：网格吸附（拖动落点必须是 GRID 的整数倍）───────────
        # 单节点拖动时 React Flow 会把最终 position 直接取整到网格上
        # （多选拖动则是整体偏移，见 snapPosition / calculateSnapOffset）。
        fresh()
        pt = pick_point(pg, "a4")
        pg.mouse.move(pt["x"], pt["y"])
        pg.mouse.down()
        pg.mouse.move(pt["x"] + 37, pt["y"] - 53, steps=12)
        pg.mouse.up()
        time.sleep(0.6)
        pos = dom_positions(pg)["a4"]
        on_grid = (round(pos["x"]) % GRID == 0) and (round(pos["y"]) % GRID == 0)
        print(f"用例6 网格吸附(网格={GRID}): 拖动(37,-53) → "
              f"落点({pos['x']:.0f},{pos['y']:.0f}) 位移({round(pos['x']-960)},{round(pos['y']-700)}) "
              f"{'✓ 正好落在网格点' if on_grid else '✗ 没吸附到网格'}")
        if not on_grid:
            ok = False

        app_errs = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app_errs else f"✗ 控制台报错: {app_errs[:3]}")
        if app_errs:
            ok = False

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_align_snap.png")
        browser.close()

    print("\n画布留作人工核对: " + BASE + "/#/c/" + cid)
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
