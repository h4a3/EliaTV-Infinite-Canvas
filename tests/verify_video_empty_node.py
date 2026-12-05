# -*- coding: utf-8 -*-
"""验证视频节点：功能条 / 输入框 按「有没有视频」此消彼长。

用户的要求（原话）：
  · **空的视频节点**：隐藏功能条，**显示输入框**；
  · **有数据的视频节点**：只显示功能条，同时**隐藏输入框**。
  （功能条 = 首帧控制/多角度/打光/高清/元素编辑/图层分离 那一排）

顺带守住另一个 bug：底部胶囊被挤成**一列竖字**（「文生视频」变四行）——
给胶囊套 `.relative` 包裹层之后，`.composer-foot .composer-pill{max-width:46%}`
的百分比以「自动宽度的包裹层」为基准解出了极窄值。

断言：
  · 空节点 + 选中   → 功能条 0、输入框 1
  · 空节点胶囊      → 单行（高度 <= 26px、white-space: nowrap）
  · 有视频 + 选中   → 功能条 1、输入框 0
  · 有视频点右上角魔杖（openGen）→ 输入框临时出现（重新生成的口子）

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。
"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
VIDEO_FILE = "73bf89ec321d"     # 素材库里现成的 mp4（只读取，不改动）

STATE = """() => {
  const node = document.querySelector('.react-flow__node[data-id="v1"]')
  if (!node) return { err: '节点没渲染' }
  const pills = [...node.querySelectorAll('.composer-foot .composer-pill')].map((b) => {
    const r = b.getBoundingClientRect()
    return { text: (b.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 22),
             h: +r.height.toFixed(1), w: +r.width.toFixed(1),
             ws: getComputedStyle(b).whiteSpace }
  })
  return {
    toolbar: node.querySelectorAll('.img-toolbar').length,
    composer: node.querySelectorAll('.node-composer').length,
    pills,
  }
}"""


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def seed(cid: str, file_id):
    api("PUT", f"/api/canvases/{cid}/graph", {
        "nodes": [{"id": "v1", "type": "video", "position": {"x": 260, "y": 160},
                   "data": {"title": "视频节点 1", "content": "", "fileId": file_id,
                            "meta": {}, "width": 480, "height": 320}}],
        "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [],
        "baseRevision": api("GET", f"/api/canvases/{cid}/graph")["revision"]})


def main():
    cid = api("POST", "/api/canvases", {"name": "视频节点闸门验证（可删）"})["id"]
    print(f"测试画布: {cid}")
    ok = True
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))

        def load():
            pg.reload()
            pg.wait_for_selector(".react-flow__node[data-id='v1']", timeout=20000)
            time.sleep(1.8)

        def select_v1():
            if pg.evaluate("""() => !!document.querySelector(
                 '.react-flow__node[data-id="v1"].selected')"""):
                return
            pg.keyboard.press("Escape")
            time.sleep(0.2)
            c = pg.evaluate("""() => { const r = document.querySelector(
              '.react-flow__node[data-id="v1"]').getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height * 0.3 } }""")
            pg.mouse.click(c["x"], c["y"])
            time.sleep(0.8)

        # ── 用例 1：空节点 + 选中 → 无功能条、有输入框 ────────────────
        seed(cid, None)
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".react-flow__node[data-id='v1']", timeout=20000)
        time.sleep(1.5)
        select_v1()
        st = pg.evaluate(STATE)
        good1 = st["toolbar"] == 0 and st["composer"] == 1
        print(f"用例1 空视频节点（已选中）: 功能条={st['toolbar']} 输入框={st['composer']} "
              f"{'✓ 隐藏功能条、显示输入框' if good1 else '✗'}")
        if not good1:
            ok = False

        # ── 用例 2：胶囊必须单行（不竖排）────────────────────────────
        squished = [q for q in st["pills"] if q["h"] > 26 or q["ws"] != "nowrap"]
        print(f"用例2 底部胶囊单行: {[(q['text'], q['h']) for q in st['pills']]}")
        print(f"      被挤成多行的: {squished if squished else '无'} "
              f"{'✓ 都是单行' if not squished and st['pills'] else '✗'}")
        if squished or not st["pills"]:
            ok = False

        # ── 用例 3：有视频 + 选中 → 有功能条、无输入框 ────────────────
        seed(cid, VIDEO_FILE)
        load()
        select_v1()
        st3 = pg.evaluate(STATE)
        good3 = st3["toolbar"] >= 1 and st3["composer"] == 0
        print(f"用例3 有视频的节点（已选中）: 功能条={st3['toolbar']} 输入框={st3['composer']} "
              f"{'✓ 只显示功能条、隐藏输入框' if good3 else '✗'}")
        if not good3:
            ok = False

        # ── 用例 4：有视频时点右上角魔杖 → 输入框临时出现（重新生成的口子）──
        wand = pg.evaluate("""() => {
          const b = document.querySelector(
            '.react-flow__node[data-id="v1"] .node-media button')
          if (!b) return null
          const r = b.getBoundingClientRect()
          return { x: r.x + r.width / 2, y: r.y + r.height / 2 }
        }""")
        if not wand:
            print("✗ 找不到视频右上角的魔杖按钮")
            ok = False
        else:
            pg.mouse.click(wand["x"], wand["y"])
            time.sleep(0.9)
            st4 = pg.evaluate(STATE)
            good4 = st4["composer"] >= 1 and st4["toolbar"] >= 1
            print(f"用例4 点魔杖（重新生成）: 功能条={st4['toolbar']} 输入框={st4['composer']} "
                  f"{'✓ 输入框临时叫出来' if good4 else '✗'}")
            if not good4:
                ok = False

        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_video_gate_state.png")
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
