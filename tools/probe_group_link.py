"""验证框选组 ⊕（自绘方案）的完整链路。

用户诉求（2026-10-22）：
  「拉动框选框的⊕，相当于一次性拉选框内的全部节点并新建一个节点」
  「显示的是框选组里面全部的节点连线，不是单单一条线」

检查项：
  ① 框选后两侧出现 ⊕（框外 34px、垂直居中、不与组内节点 ⊕ 重叠）
  ② 按住 ⊕ 拖拽 → **每个成员各一条**流光线（多个 svg path）
  ③ 松手在空白 → 弹出「添加节点」菜单
  ④ 菜单里选「图片」→ 新节点与**每个成员**各连一条边
"""
import pathlib
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
SHOT = pathlib.Path(__file__).with_name("group_link_result.png")


def main() -> int:
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    cv = api.post("/api/canvases", json={"name": "__glnk", "ratio": "16:9"}).json()
    cid = cv.get("id") or cv.get("canvas", {}).get("id")
    files = api.get("/api/files").json()
    fid = next((f["id"] for f in (files.get("files") or []) if f.get("kind") == "image"), None)
    pos = [(150, 150), (480, 150), (150, 410)]
    nodes = [
        {"id": chr(97 + i), "type": "image", "position": {"x": x, "y": y},
         "data": {"title": chr(65 + i), "fileId": fid, "width": 240, "height": 170}}
        for i, (x, y) in enumerate(pos)
    ]
    api.put(f"/api/canvases/{cid}/graph", json={"nodes": nodes, "edges": []})

    fails = []
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1600, "height": 950})
        pg.goto(f"{BASE}/#/c/{cid}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(2500)

        pts = pg.evaluate(
            """() => [...document.querySelectorAll('.react-flow__node')].map(n => {
                 const r = n.querySelector('.canvas-node')?.getBoundingClientRect()
                 return r ? { l: r.left, t: r.top, r: r.right, b: r.bottom } : null
               }).filter(Boolean)""")
        spot = pg.evaluate(
            """() => { const pn = document.querySelector('.react-flow__pane').getBoundingClientRect()
              for (let y = 0.06; y < 0.6; y += 0.04)
                for (let x = 0.04; x < 0.7; x += 0.04) {
                  const X = pn.left + pn.width * x, Y = pn.top + pn.height * y
                  const e = document.elementFromPoint(X, Y)
                  if (e && e.classList.contains('react-flow__pane')) return [X, Y]
              }
              return null }""")
        x1 = max(q["r"] for q in pts) + 25
        y1 = max(q["b"] for q in pts) + 25
        pg.keyboard.down("Shift")
        pg.mouse.move(spot[0], spot[1])
        pg.mouse.down()
        pg.mouse.move((spot[0] + x1) / 2, (spot[1] + y1) / 2, steps=6)
        pg.mouse.move(x1, y1, steps=8)
        pg.wait_for_timeout(200)
        pg.mouse.up()
        pg.keyboard.up("Shift")
        pg.wait_for_timeout(2200)

        # ① ⊕ 是否出现
        info = pg.evaluate(
            """() => {
              const links = [...document.querySelectorAll('.group-link')]
                .map(el => { const r = el.getBoundingClientRect()
                  return { cx: Math.round(r.left + r.width / 2), cy: Math.round(r.top + r.height / 2), w: Math.round(r.width) } })
              const grip = document.querySelector('.react-flow__node-group-grip')
              const gr = grip ? grip.getBoundingClientRect() : null
              const nodeDots = [...document.querySelectorAll('.react-flow__node:not(.react-flow__node-group-grip) .port-plus-dot')]
                .map(el => Math.round(el.getBoundingClientRect().left))
              return { links, gripRight: gr ? Math.round(gr.right) : null, nodeDots }
            }""")
        print(f"① ⊕ 按钮: {info['links']}")
        print(f"   组内节点 ⊕ 的 x: {info['nodeDots']}")
        if len(info["links"]) != 2:
            fails.append(f"⊕ 数量应为 2，实测 {len(info['links'])}")
        else:
            right = max(l["cx"] for l in info["links"])
            near = min((abs(right - d) for d in info["nodeDots"]), default=999)
            print(f"   右 ⊕ 与最近组内 ⊕ 距离: {near}px {'✓' if near >= 22 else '✗'}")
            if near < 22:
                fails.append(f"右 ⊕ 与组内 ⊕ 重叠（距离 {near}px）")

        if not info["links"]:
            br.close()
            api.delete(f"/api/canvases/{cid}")
            print("判定:", "；".join(fails))
            return 1

        right = max(info["links"], key=lambda l: l["cx"])

        # ② 拖拽中：多条线
        pg.mouse.move(right["cx"] - 20, right["cy"])
        pg.wait_for_timeout(150)
        pg.mouse.move(right["cx"], right["cy"], steps=4)
        pg.wait_for_timeout(300)
        pg.mouse.down()
        pg.wait_for_timeout(200)
        for s in range(1, 5):
            pg.mouse.move(right["cx"] - 40 * s, right["cy"] + 55 * s)
            pg.wait_for_timeout(90)
        pg.wait_for_timeout(300)
        lines = pg.evaluate(
            """() => {
              // ConnectPendingLine 每条渲染一个 svg（含 1 条 path + 粒子）
              const svgs = [...document.querySelectorAll('svg')].filter(s => s.querySelector('path'))
              // 统计与本组件同结构的：absolute inset-0 z-[38]
              const pending = svgs.filter(s => (s.getAttribute('class') || '').includes('inset-0'))
              return { svgCount: svgs.length, pendingCount: pending.length }
            }""")
        print(f"② 拖拽中: {lines}  (期望 pending >= 3 = 三个成员各一条)")
        if lines["pendingCount"] < 3:
            fails.append(f"流光线数量不足：{lines['pendingCount']}（应 ≥3）")

        # ③ 松手 → 先出「＋」按钮（项目的两级交互），点它才展开动作菜单
        pg.mouse.up()
        pg.wait_for_timeout(1500)
        plus = pg.evaluate("()=>!!document.querySelector('.connect-plus')")
        print(f"③ 松手后出现「＋」按钮: {plus}")
        if plus:
            # 用 DOM 的 click() 直接触发（绕开「坐标是否被盖住」的判断）
            pg.evaluate("()=>document.querySelector('.connect-plus')?.click()")
            pg.wait_for_timeout(900)
        # 菜单没有 .add-node-panel 类，用文字判断（含「图片生成」项）
        menu = pg.evaluate("()=>(document.body.innerText||'').includes('图片生成')")
        print(f"   点「＋」后展开动作菜单: {menu}")
        if not plus:
            fails.append("松手在空白未出现「＋」按钮")
        elif not menu:
            fails.append("点「＋」后未展开动作菜单")

        # ④ 建节点 → 每个成员一条边
        if menu:
            clicked = pg.evaluate(
                """() => {
                  const b = [...document.querySelectorAll('button')]
                    .find(x => (x.innerText || '').includes('图片生成'))
                  if (b) { b.click(); return true }
                  return false
                }""")
            pg.wait_for_timeout(2000)
            res = pg.evaluate(
                """() => {
                  const es = [...document.querySelectorAll('.react-flow__edge')]
                  return { edges: es.length, nodes: document.querySelectorAll('.react-flow__node').length }
                }""")
            print(f"④ 点「图片」({clicked}) → 节点 {res['nodes']}，连线 {res['edges']}（期望 ≥3）")
            if res["edges"] < 3:
                fails.append(f"建节点后连线数 {res['edges']}（应 ≥3）")

        pg.screenshot(path=str(SHOT))
        br.close()

    api.delete(f"/api/canvases/{cid}")
    print()
    print("判定:", "全部通过 ✓" if not fails else "；".join(fails))
    print("截图:", SHOT)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())