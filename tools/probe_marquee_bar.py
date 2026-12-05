"""验证：框选（Shift + 左键拖）时节点功能条不显示。

用户 2026-10-21：「shift+左键框选节点的时候不要显示功能条」。
实现：Editor.tsx 给 .react-flow 切suppress-node-bar 类，
     index.css `.react-flow.suppress-node-bar .img-toolbar{display:none}`。

跑法：.venv/Scripts/python.exe tools/probe_marquee_bar.py
"""
import pathlib
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "153fdbe60cd2"    # 「图片生成」：图片节点(有 fileId → 有功能条) + 视频节点


def find_target() -> tuple[str, str]:
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    g = api.get(f"/api/canvases/{CANVAS}/graph").json()
    for n in g.get("nodes") or []:
        d = n.get("data") or {}
        if n.get("type") == "image" and d.get("fileId"):
            return n["id"], "image"
    raise SystemExit("!! 没找到带图��数据的节点")


def main() -> int:
    nid, _ = find_target()
    shots = pathlib.Path(__file__).with_name("marquee_bar.png")
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/#/c/{CANVAS}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(2500)

        state = """() => {
          const rf = document.querySelector('.react-flow');
          const bar = document.querySelector('.img-toolbar');
          // display:none 时 getBoundingClientRect 全 0，用它判断更可靠
          const visible = bar ? (bar.getBoundingClientRect().height > 0) : null;
          return { cls: rf.className, barExists: !!bar, barVisible: visible };
        }"""

        print("① 初始（未选中）:", pg.evaluate(state))

        # 点选节点 → 功能条应出现
        pg.evaluate(
            """(id) => {
              const n = document.querySelector(`.react-flow__node[data-id="${id}"] .canvas-node`);
              const r = n.getBoundingClientRect();
              const ev = (t) => n.dispatchEvent(new MouseEvent(t, {
                bubbles: true, cancelable: true,
                clientX: r.left + r.width / 2, clientY: r.top + r.height / 2,
                button: 0, buttons: t === 'mouseup' ? 0 : 1 }));
              ev('pointerdown'); ev('mousedown'); ev('mouseup'); ev('click');
            }""",
            nid,
        )
        pg.wait_for_timeout(700)
        s1 = pg.evaluate(state)
        print("② 单击选中后:", s1, "→ 功能条应可见:", s1["barVisible"] is True)

        # Shift + 左键从空白拖出一个框 —— 拖动过程中应压制
        pg.evaluate("() => { const el=document.querySelector('.react-flow'); el.classList.remove('suppress-node-bar') }")
        vp = pg.query_selector(".react-flow__pane")
        box = vp.bounding_box()
        x0, y0 = box["x"] + 40, box["y"] + 40
        x1, y1 = box["x"] + box["width"] - 40, box["y"] + box["height"] - 40
        # ⚠️ 起点必须落在**真正的空白画布**上：固定偏移可能踩到浮动胶囊/节点，
        #    那样 React Flow 不会走onSelectionStart（实测起点是 .float-cap）。
        #    先扫一圈找到没有元素遮挡的点。
        spot = pg.evaluate(
            """() => {
              const pane = document.querySelector('.react-flow__pane').getBoundingClientRect();
              for (let fy = 0.06; fy < 0.5; fy += 0.04) {
                for (let fx = 0.04; fx < 0.6; fx += 0.04) {
                  const x = pane.left + pane.width * fx, y = pane.top + pane.height * fy;
                  const e = document.elementFromPoint(x, y);
                  if (e && e.classList.contains('react-flow__pane')) return [x, y];
                }
              }
              return null;
            }"""
        )
        if spot:
            x0, y0 = spot
        x1 = min(x1, box["x"] + box["width"] - 20)
        y1 = min(y1, box["y"] + box["height"] - 20)

        pg.keyboard.down("Shift")
        pg.mouse.move(x0, y0)
        # 诊断：起点下方到底是什么元素（落在节点上会走 onNodeDragStart 而非 onSelectionStart）
        under = pg.evaluate(
            "([x, y]) => { const e = document.elementFromPoint(x, y); "
            "return e ? (e.className || e.tagName) : 'null' }",
            [x0, y0],
        )
        print("   起点元素:", under)
        pg.mouse.down()
        await_frames = pg.evaluate(
            """async () => {
              const seen = [];
              for (let i = 0; i < 10; i++) {
                await new Promise(r => requestAnimationFrame(r));
                seen.push(document.querySelector('.react-flow').className);
              }
              return seen;
            }"""
        )
        pg.mouse.move((x0 + x1) // 2, (y0 + y1) // 2, steps=6)
        pg.wait_for_timeout(120)
        s2 = pg.evaluate(state)
        print("③ 框选拖动中:", s2)
        print("   拖动期间 class 变化:", await_frames[:4], "…")
        pg.screenshot(path=str(shots))
        pg.mouse.move(x1, y1, steps=6)
        pg.wait_for_timeout(150)
        pg.mouse.up()
        pg.keyboard.up("Shift")
        pg.wait_for_timeout(700)
        s3 = pg.evaluate(state)
        print("④ 框选松手后:", s3)

        ok = (
            s1["barVisible"] is True        # 单击后功能条正常出现
            and "suppress-node-bar" in s2["cls"]   # 框选中已压制
            and s2["barVisible"] is not True        # 且功能条确实不可见
            and "suppress-node-bar" in s3["cls"]   # 框选定下后仍压制（改显示分组工具条）
        )
        print()
        print("判定:", "通过" if ok else "未通过")
        print("截图:", shots)
        br.close()
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())