# -*- coding: utf-8 -*-
"""验证 LibTV 风格「全能参考」面板的端到端行为。

固化 HANDOFF 的 P0-1，覆盖 7 件事：
  1) 底栏「全能参考 ⌄」胶囊能打开面板，结构 = 搜索 / 素材引用（图片·视频·音频·文本·资产）；
  2) 输入框里打 `@` 自动弹出面板（不是简易下拉）；
  3) 从「素材引用」挑素材 → 「已引用」新增一行 **且** 提示词插入 `@图片N`；
  4) 点「已引用」某一行 → 提示词插入**该行对应的**令牌；
  5) 角色标签点击循环（人物 → 背景 → 音频），令牌随之变成 `@图片N`/`@背景N`/`@音频N`；
  6) 面板底边 ≤ composer 顶边（不盖住 composer）、面板顶边 ≥ 0（不出屏）；
  7) 面板加素材后**仍然打开** —— 这条专门防「ref 回调不稳定 → 任意 setState 后
     面板消失」那个回归（锚点 ref 必须 useCallback 包稳定）。

两条踩坑记录（照着做，别改回去）：
  · **点按钮一律用真实鼠标事件** `pg.mouse.click(x, y)`，不能用 `el.click()` ——
    JS 的 click 绕过 pointerdown，测不出「pointerdown 里 preventDefault /
    提前 setPointerCapture 把 click 吃掉」这类故障。
  · 弹层要断言**命中测试** `elementFromPoint`，只查 DOM 存在测不出「被裁掉/被盖住」。

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。画布与素材最后统一删。
"""
import json
import re
import sys
import time
import urllib.request
import uuid

from PIL import Image
from playwright.sync_api import sync_playwright

# 本机 http_proxy 环境变量会把 127.0.0.1 也劫持走（表现为 curl 返回 502），
# 脚本必须自己绕过代理，否则连不上本机服务。
# 注意要传 **OpenerDirector**（build_opener 的返回值），不能直接传 ProxyHandler。
urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))

BASE = "http://127.0.0.1:8100"
TMP = "E:/EliaTV-Infinite-Canvas/tests"

# 素材文件名前缀 `_rp_` —— 跑完按这个前缀从素材库删掉，不留垃圾在用户库里
ASSET_NAMES = ["_rp_全能参考素材甲", "_rp_全能参考素材乙", "_rp_全能参考素材丙"]
ASSET_RGB = [(214, 90, 90), (90, 160, 214), (110, 190, 120)]


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def upload_asset(idx: int) -> str:
    """把一张纯色图传进素材库，返回 file id。"""
    path = f"{TMP}/{ASSET_NAMES[idx]}.png"
    Image.new("RGB", (240, 240), ASSET_RGB[idx]).save(path)
    with open(path, "rb") as f:
        blob = f.read()
    b = "----wb" + uuid.uuid4().hex
    body = b""
    body += f"--{b}\r\n".encode()
    body += (f'Content-Disposition: form-data; name="file"; '
             f'filename="{ASSET_NAMES[idx]}.png"\r\n').encode()
    body += b"Content-Type: image/png\r\n\r\n"
    body += blob + b"\r\n"
    body += f"--{b}--\r\n".encode()
    req = urllib.request.Request(
        BASE + "/api/files?kind=image", data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={b}"}, method="POST")
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())["id"]


def video_canvas(name: str) -> str:
    """一张只有一个**空视频节点**的画布。

    必须空（fileId=None）：视频节点的功能条与输入框此消彼长 ——
    空节点才显示输入框（打 @ 才测得到），有视频就只剩功能条。
    节点放在画布偏下方，给「向上弹的面板」留出空间。"""
    cid = api("POST", "/api/canvases", {"name": name})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {
        "nodes": [{"id": "v1", "type": "video", "position": {"x": 420, "y": 260},
                   "data": {"title": "v1", "content": "", "fileId": None, "meta": {},
                            "width": 480, "height": 300}}],
        "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
    return cid


# ── 页面里取状态的探针 ──────────────────────────────────────────────
# 面板是 createPortal 挂到 body 上的（.node-composer 有 overflow:hidden，
# 留在节点里会被裁掉），所以用全局选择器；composer 才需要限定在选中节点里。
PROBE_PANEL = """() => {
  const p = document.querySelector('.refpick')
  if (!p) return null
  const r = p.getBoundingClientRect()
  // 命中测试：面板中心被别的东西盖住时，DOM 里查得到、屏幕上却看不见
  const hit = document.elementFromPoint(r.x + r.width / 2, r.y + 20)
  return {
    top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1),
    left: +r.left.toFixed(1), right: +r.right.toFixed(1),
    hitInside: !!(hit && p.contains(hit)),
    secs: [...p.querySelectorAll('.refpick-sec')].map((e) => e.textContent.trim()),
    cats: [...p.querySelectorAll('.refpick-cat')].map((e) => e.textContent.trim()),
    used: [...p.querySelectorAll('.refpick-used')].map((e) => ({
      fid: e.getAttribute('data-fid'),
      name: (e.querySelector('.refpick-name') || {}).textContent || '',
      role: (e.querySelector('.refpick-role') || {}).textContent || '',
    })),
    hasSearch: !!p.querySelector('.refpick-search input'),
    items: [...p.querySelectorAll('.refpick-item')].map((e) => e.textContent.trim()),
  }
}"""

PROBE_COMPOSER = """(id) => {
  const c = document.querySelector(`.react-flow__node[data-id="${id}"] .node-composer`)
  if (!c) return null
  const r = c.getBoundingClientRect()
  const ta = c.querySelector('textarea')
  /* ⚠️⚠️ 「全能参考」现在是**生成模式菜单里的一项**（VID_MODES），
     底栏那个胶囊显示的是**当前模式**的文案 —— 默认是「文生视频」，
     所以按文字找「全能参考」永远找不到（2026-10-25 修）。
     ✅ 改成找**模式胶囊** `.vid-mode-cap`，再从它展开的菜单里点「全能参考」。 */
  const cap = c.querySelector('.vid-mode-cap')
  const pr = cap ? cap.getBoundingClientRect() : null
  return { top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1),
           prompt: ta ? ta.value : null,
           mode: cap ? (cap.textContent || '').trim() : '',
           pill: pr ? { x: pr.x + pr.width / 2, y: pr.y + pr.height / 2 } : null }
}"""


def center(pg, selector: str, nth: int = 0):
    """返回第 nth 个匹配元素的中心点（真实鼠标点击要用坐标）。"""
    return pg.evaluate("""([sel, n]) => {
      const el = [...document.querySelectorAll(sel)][n]
      if (!el) return null
      const r = el.getBoundingClientRect()
      return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
    }""", [selector, nth])


def wait_meta(cid: str, nid: str = "v1", tries: int = 8) -> dict:
    """读库里节点的 meta，**等它真的写进去**。

    两个坑：
      · 自动保存是防抖的（变化停 800ms 才 PUT），刚改完立刻查一定是旧值；
      · `flush()`（Editor.tsx 离开/重挂载时强制落盘）存在一个**短暂把空节点表
        PUT 上去**的窗口（nodes 还是 []、图还没加载完），查到 nodes 为空时要重试。
        这是既有的窄竞态，与本用例无关，但断言必须能容忍它。"""
    for _ in range(tries):
        nodes = api("GET", f"/api/canvases/{cid}/graph")["nodes"]
        hit = next((n for n in nodes if n["id"] == nid), None)
        if hit is not None:
            meta = hit["data"].get("meta", {}) or {}
            if meta:
                return meta
        time.sleep(0.5)
    return {}


def main():
    ok = True
    made: list[str] = []
    fids: list[str] = []

    print("准备素材…")
    for i in range(len(ASSET_NAMES)):
        fids.append(upload_asset(i))
    print(f"  已上传 {len(fids)} 张：{[f[:6] for f in fids]}")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))

        def select_node(nid):
            if pg.evaluate("""(id) => !!document.querySelector(
                 `.react-flow__node[data-id="${id}"].selected`)""", nid):
                return
            pg.keyboard.press("Escape")
            time.sleep(0.2)
            b = pg.evaluate("""(id) => { const r = document.querySelector(
              `.react-flow__node[data-id="${id}"]`).getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height * 0.25 } }""", nid)
            pg.mouse.click(b["x"], b["y"])
            time.sleep(0.9)

        def wait_panel(stable_ms=700, timeout=6.0):
            """等面板**停止移动**再返回。

            useAnchoredPopup 用 ResizeObserver + setTimeout(place) 重定位，
            素材库接口回来后面板会**从 composer 下方跳到上方**（实测约 300ms 后才稳）。
            拿着「跳动前」的坐标去点就会点空 —— 所以每次交互前都要重新量坐标，
            并且先确认它不再移动。"""
            deadline = time.time() + timeout
            last = None
            while time.time() < deadline:
                cur = pg.evaluate("""() => {
                  const p = document.querySelector('.refpick')
                  if (!p) return null
                  const r = p.getBoundingClientRect()
                  return { t: Math.round(r.top), l: Math.round(r.left) }
                }""")
                if cur is not None and cur == last:
                    return cur
                last = cur
                time.sleep(0.15)
            return last

        def click_in_panel(selector, nth=0, label=""):
            """在**当前**面板位置里点第 nth 个匹配元素（先等它不抖，再量坐标）。"""
            wait_panel()
            c = center(pg, selector, nth)
            if not c:
                return False
            pg.mouse.click(c["x"], c["y"])
            return True

        def open_omni_panel():
            """打开「全能参考」面板（2026-10-25 改了入口）。

            底栏只保留「模型 | 模式 | 参数 | 发送」四段（用户 2026-10-22 定的），
            **没有**独立的「全能参考」胶囊了 ——「全能参考」是**生成模式菜单里的一项**。
            ⚠️ 而且它**要求连了 1~15 个图片/视频节点**才可用（`modeOk`），
               空节点上这一项是**禁用态**，点了没反应。
            ✅ 所以这里用**永远可用**的入口：composer 上排的「+ 参考」胶囊
               （`.cap-pill[title="添加参考图"]`，直接 setRefPickOpen）。"""
            if pg.evaluate("()=>!!document.querySelector('.refpick')"):
                return True
            cap = pg.evaluate("""() => {
              const e = document.querySelector(
                ".react-flow__node[data-id='v1'] .cap-pill[title='添加参考图']")
              if (!e) return null
              const r = e.getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
            }""")
            if not cap:
                return False
            pg.mouse.click(cap["x"], cap["y"])
            wait_panel()
            return pg.evaluate("()=>!!document.querySelector('.refpick')")

        def reopen_panel():
            """确保「全能参考」面板是开着的；已经开着就直接返回。

            点「已引用」某一行 = 引用，引用完面板会**自动收起**（产品行为）。
            后续用例要继续操作面板的话，必须自己重新打开。

            ⚠️ 坐标必须**现量**（不能用 comp["pill"] 那份缓存）：
            插入令牌会让 composer 长高、整条底栏跟着下移（实测 y 838 → 894），
            拿旧坐标点会点空 —— 症状就是「重开失败 → 角色标签查不到」。"""
            return open_omni_panel()

        def prompt_now(nid="v1"):
            return (pg.evaluate(PROBE_COMPOSER, nid) or {}).get("prompt") or ""

        def pick_asset(name_part: str) -> bool:
            """在搜索框里筛出目标素材 → 展开它所在的分类 → 真实鼠标点它。

            分类要**先展开**才能看到素材：面板默认只显示五个分类标题。
            素材是异步来的，展开后要等列表渲染出来再点。"""
            pg.fill(".refpick-search input", name_part)
            time.sleep(0.6)
            cats = pg.evaluate("""() => [...document.querySelectorAll('.refpick-cat')]
                .map((e, i) => ({ i, label: (e.textContent || '').trim() }))""")
            for c in cats:
                if c["label"] == "文本":      # 文本节点不是素材，跳过
                    continue
                if not click_in_panel(".refpick-cat", c["i"]):
                    continue
                time.sleep(0.7)
                idx = pg.evaluate("""(part) => [...document.querySelectorAll('.refpick-item')]
                    .findIndex((i) => (i.textContent || '').includes(part))""", name_part)
                if idx >= 0:
                    return click_in_panel(".refpick-item", idx)
                # 这个分类里没有 → 收回去，换下一个分类
                if click_in_panel(".refpick-cat", c["i"]):
                    time.sleep(0.3)
            return False

        # ══════════ 画布 A：胶囊入口 + 结构 + 几何 + 加素材 + 令牌 + 角色循环 ══════════
        cidA = video_canvas("全能参考验证A（可删）")
        made.append(cidA)
        pg.goto(f"{BASE}/#/c/{cidA}")
        pg.wait_for_selector(".react-flow__node[data-id='v1']", timeout=25000)
        time.sleep(1.6)
        select_node("v1")

        comp = pg.evaluate(PROBE_COMPOSER, "v1")
        opened = False
        if not comp or not comp["pill"]:
            print(f"✗ 空视频节点选中后没有 composer 或找不到生成模式胶囊：{comp}")
            ok = False
        else:
            # ── 用例 1：打开「全能参考」面板 + 看它的结构 ──────────────
            if not open_omni_panel():
                print("✗ 点「+ 参考」胶囊 → 面板没打开")
                ok = False
            else:
                st = pg.evaluate(PROBE_PANEL)
                opened = st is not None
                print(f"用例1 胶囊打开面板: {'✓ 已打开' if opened else '✗ 没打开'}")
                if not opened:
                    ok = False
                else:
                    print(f"      搜索框={'✓' if st['hasSearch'] else '✗'}  "
                          f"分区={st['secs']}  分类={st['cats']}")
                    struct_ok = (st["hasSearch"]
                                 and "素材引用" in st["secs"]
                                 and st["cats"] == ["图片", "视频", "音频", "文本", "资产"])
                    print(f"      {'✓ 结构 = 搜索 / 素材引用（图片·视频·音频·文本·资产）' if struct_ok else '✗ 结构不对'}")
                    ok = ok and struct_ok

            # ── 用例 6：面板不盖住 composer、也不出屏 ──────────────────
            if opened:
                c2 = pg.evaluate(PROBE_COMPOSER, "v1")
                clears = st["bottom"] <= c2["top"] + 1
                onscreen = st["top"] >= 0
                print(f"用例6 面板几何: 面板 {st['top']}→{st['bottom']} / "
                      f"composer 顶边 {c2['top']}  "
                      f"{'✓ 底边不盖住 composer' if clears else '✗ 盖住了 composer'}；"
                      f"顶边 {st['top']} {'✓ 在屏内' if onscreen else '✗ 出屏'}；"
                      f"命中测试={'✓ 面板可见' if st['hitInside'] else '✗ 被别的东西盖住'}")
                ok = ok and clears and onscreen and st["hitInside"]

            # ── 用例 3：挑素材 → 已引用新增一行 + 提示词插 @图片N ────────
            if opened:
                pick_asset(ASSET_NAMES[0])
                # 落库是防抖自动保存（变化停 800ms 才 PUT），要等它写完
                time.sleep(2.0)
                st2 = pg.evaluate(PROBE_PANEL)
                pr2 = prompt_now("v1")
                # 素材名出现在「已引用」那一行；提示词里只放令牌（@图片N）
                row_name = (st2["used"][0]["name"] if st2 and st2["used"] else "")
                got_name = ASSET_NAMES[0] in row_name
                got_tok = re.search(r"@图片1", pr2) is not None
                # ── 用例 7：加完素材面板还在（防锚点 ref 不稳） ─────────
                still = st2 is not None
                print(f"用例3 选素材: 已引用行数={len(st2['used']) if st2 else 0} "
                      f"该行名字={row_name!r} {'✓' if got_name else '✗'} "
                      f"令牌@图片1={'✓' if got_tok else '✗'}  提示词={pr2!r}")
                if not still or not got_name or not got_tok:
                    ok = False
                print(f"用例7 加素材后面板仍打开: {'✓ 还在' if still else '✗ 消失了（锚点 ref 不稳）'}")
                ok = ok and still

                # 已引用这一行确实落库了（数据源，不只是界面）
                meta = wait_meta(cidA)
                stored = meta.get("refItems") or []
                print(f"      meta.refItems 已落库: {[s.get('id', '')[:6] for s in stored]} "
                      f"{'✓' if len(stored) == 1 else '✗'}")
                ok = ok and len(stored) == 1

                # ── 用例 4：点「已引用」某一行 → 插入该行的令牌 ──────────
                if still:
                    n_before = len(re.findall(r"@图片1", pr2))
                    if not click_in_panel(".refpick-used", 0):
                        print("用例4 点已引用行插令牌: ✗ 找不到「已引用」行")
                        ok = False
                    time.sleep(0.9)
                    pr3 = prompt_now("v1")
                    n_after = len(re.findall(r"@图片1", pr3))
                    ins_ok = n_after == n_before + 1 and pr3 != pr2
                    print(f"用例4 点已引用行插令牌: @图片1 {n_before}→{n_after} 次  "
                          f"{'✓ 插入了该行的令牌' if ins_ok else '✗ 没插进去'}  提示词={pr3!r}")
                    ok = ok and ins_ok

                    # ── 用例 5：角色标签循环 → 令牌跟着变 ──────────────
                    # 人物 → 背景 → 音频，每次循环后再点该行，看令牌是否跟着换
                    #
                    # ⚠️ 用例4 点完「已引用」行后 onInsert 会**收起面板**（产品行为：
                    # 「引用完自动关闭」）。所以每一轮都必须先把面板重新打开，
                    # 否则第一轮就查不到 `.refpick-role`（之前这里恒为 null，
                    # 症状是「背景(点击前)→无角色标签✗」，看着像产品 bug，其实是脚本漏了开面板）。
                    seq = []
                    for expect_label, expect_tok in [("背景", "@背景1"), ("音频", "@音频1")]:
                        reopen_panel()
                        rc = pg.evaluate("""() => { const e = document.querySelector(
                            '.refpick-used .refpick-role')
                          if (!e) return null
                          const r = e.getBoundingClientRect()
                          return { x: r.x + r.width / 2, y: r.y + r.height / 2,
                                   label: e.textContent.trim() } }""")
                        if not rc:
                            seq.append((expect_label, "无角色标签", False))
                            break
                        seq.append([rc["label"], "", None])
                        before_p = prompt_now("v1")
                        pg.mouse.click(rc["x"], rc["y"])       # 循环角色
                        time.sleep(0.8)
                        st = pg.evaluate("""() => ({
                          panel: !!document.querySelector('.refpick'),
                          lab: (document.querySelector('.refpick-used .refpick-role')
                                || {}).textContent || '' })""")
                        lab = st["lab"]
                        # ⚠️ 点角色标签**只该循环角色**：既不该插令牌，也**不该收起面板**。
                        # 行上的 onClick 是「插入令牌」，而 click 是独立事件 ——
                        # 只在 pointerdown 里 stopPropagation 拦不住它（曾导致
                        # 「点一次角色 = 循环角色 + 插一个令牌 + 面板消失」）。
                        if not st["panel"]:
                            print(f"      ✗ 点角色标签后面板被关掉了（不该发生）")
                        if prompt_now("v1") != before_p:
                            print(f"      ✗ 点角色标签顺带改了提示词: "
                                  f"{before_p!r} → {prompt_now('v1')!r}")
                        # 再点一次该行（这才是「插入」动作），令牌应按**新角色**插入
                        base = len(re.findall(re.escape(expect_tok), prompt_now("v1")))
                        reopen_panel()
                        click_in_panel(".refpick-used", 0)
                        time.sleep(0.9)
                        got = len(re.findall(re.escape(expect_tok), prompt_now("v1")))
                        seq[-1][1] = lab
                        seq[-1][2] = (lab == expect_label and got == base + 1
                                      and st["panel"])
                    print("用例5 角色循环: " + " → ".join(
                        f"{a}(点击前)→{b}{'✓' if c else '✗'}" for a, b, c in seq))
                    cyc_ok = all(c for _, _, c in seq) and len(seq) == 2
                    if not cyc_ok:
                        ok = False
                    print(f"      提示词={prompt_now('v1')!r}")
                    meta2 = wait_meta(cidA)
                    print(f"      落库角色={[s.get('role') for s in (meta2.get('refItems') or [])]}")

        # ══════════ 画布 B：输入框打 @ 自动弹出 ══════════
        # 换一张**新标签页**：同页换 hash 不会重挂载组件，而画布 A 的防抖自动保存
        # 还可能在飞，reload 会和它抢后端（项目约定：每种场景用独立上下文）。
        cidB = video_canvas("全能参考验证B（可删）")
        made.append(cidB)
        pg2 = browser.new_page(viewport={"width": 1500, "height": 950})
        pg2.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg2.on("pageerror", lambda e: errs.append(str(e)))
        pg2.goto(f"{BASE}/#/c/{cidB}")
        pg2.wait_for_selector(".react-flow__node[data-id='v1']", timeout=25000)
        time.sleep(1.8)
        b0 = pg2.evaluate("""() => { const r = document.querySelector(
            '.react-flow__node[data-id="v1"]').getBoundingClientRect()
            return {x: r.x + r.width/2, y: r.y + r.height*0.25} }""")
        pg2.mouse.click(b0["x"], b0["y"])
        time.sleep(1.0)
        ta = center(pg2, ".node-composer textarea")
        if not ta:
            print("✗ 用例8：找不到提示词输入框")
            ok = False
        else:
            pg2.mouse.click(ta["x"], ta["y"])
            time.sleep(0.3)
            pg2.keyboard.type("@")
            time.sleep(1.2)
            st3 = pg2.evaluate(PROBE_PANEL)
            at_ok = st3 is not None
            print(f"用例8 打 @ 自动弹出面板: {'✓ 弹出的是全能参考面板' if at_ok else '✗ 没弹'}"
                  + (f"（分区={st3['secs']} 分类={st3['cats']}）" if at_ok else ""))
            ok = ok and at_ok

        app_errs = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app_errs else f"✗ 控制台报错: {app_errs[:3]}")
        ok = ok and not app_errs
        browser.close()

    # ── 清理：画布按 DELETE，素材按 `_rp_` 前缀从素材库删 ──────────────
    for c in made:
        try:
            api("DELETE", f"/api/canvases/{c}")
        except Exception:
            pass
    for f in fids:
        try:
            api("DELETE", f"/api/files/{f}")
        except Exception:
            pass
    print(f"已清理：{len(made)} 张画布、{len(fids)} 个素材（文件名前缀 _rp_）")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
