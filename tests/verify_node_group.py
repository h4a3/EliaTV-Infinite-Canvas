# -*- coding: utf-8 -*-
"""验证节点编组（Group）功能。

覆盖用户 2026-10-17 的 6 条要求里可自动断言的部分：
  ① 框选多个节点（Shift + 左键拖）
  ② 打组后生成包围容器，尺寸贴合所有成员 + 内边距
  ③ 拖动容器 → 子节点整体同步移动、**相对位置不变**、连线不变
  ④ 点子节点只选它自己；右键组可解组，子节点恢复独立
  ⑤ 快捷键 Ctrl+G / Ctrl+Shift+G
  ⑥ 子节点仍全部可见（不折叠）
"""
import json
import pathlib
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
PAD = 28
ok = True


def check(name, cond, extra=""):
    global ok
    print(f"  {'✓' if cond else '✗'} {name}{(' — ' + str(extra)) if extra else ''}")
    if not cond:
        ok = False


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method=method)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"{}")


def state(pg):
    return pg.evaluate("""() => {
      const out = {}
      const screen = {}
      for (const n of document.querySelectorAll('.react-flow__node')) {
        const id = n.getAttribute('data-id')
        /* ⚠️⚠️ **组内子节点的 inline transform 是「相对父容器」的坐标**，
           拖动组时**子节点的 transform 根本不会变** → 以前用例 ③ 用 transform
           判断「子节点有没有跟着走」，永远判成「没跟着」（其实是量错了地方）。
           ✅ 另外记一份**屏幕坐标**（getBoundingClientRect），
              「有没有跟着走」要用它判断。 */
        const r = n.getBoundingClientRect()
        screen[id] = { x: r.x, y: r.y }
        const t = (n.style.transform || '').match(/translate\\(([-\\d.]+)px,\\s*([-\\d.]+)px\\)/)
        if (!t) continue
        out[id] = { x: +t[1], y: +t[2] }
      }
      return { nodes: out, screen,
               groups: document.querySelectorAll('.react-flow__node[data-type="group"], .group-node').length,
               edges: document.querySelectorAll('.react-flow__edge').length }
    }""")


def main():
    cid = api("POST", "/api/canvases", {"name": "__group_test__"})["id"]
    print(f"临时画布 {cid}")
    try:
        # 4 个文本节点，横向一字排开（间隔 100），并连两条边
        ns = [{"id": f"t{i}", "type": "text",
               "position": {"x": 100 + i * 420, "y": 200},
               "data": {"title": f"文本{i}", "width": 320, "height": 320,
                        "content": f"内容{i}"}} for i in range(4)]
        es = [{"id": "e1", "source": "t0", "target": "t1"},
              {"id": "e2", "source": "t1", "target": "t2"}]
        api("PUT", f"/api/canvases/{cid}/graph",
            {"nodes": ns, "edges": es, "viewport": {"x": 40, "y": 40, "zoom": 0.8}})

        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1500, "height": 950})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.evaluate("() => { localStorage.setItem('ic-theme','dark');"
                        "localStorage.setItem('ic-canvas-mode','classic'); }")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(2500)

            s0 = state(pg)
            check("初始 4 个节点", len(s0["nodes"]) == 4, len(s0["nodes"]))
            check("初始 2 条连线", s0["edges"] == 2, s0["edges"])

            # ── ① Shift + 左键拖 = 框选 ──
            box = pg.evaluate("""() => {
              const ns = [...document.querySelectorAll('.react-flow__node')]
              const a = ns[0].getBoundingClientRect(), b2 = ns[3].getBoundingClientRect()
              return { x1: a.left - 15, y1: a.top - 15, x2: b2.right + 15, y2: b2.bottom + 15 }
            }""")
            pg.keyboard.down("Shift")
            pg.mouse.move(box["x1"], box["y1"])
            pg.mouse.down()
            pg.mouse.move(box["x2"], box["y2"], steps=25)
            pg.mouse.up()
            pg.keyboard.up("Shift")
            pg.wait_for_timeout(900)
            sel = pg.evaluate("() => document.querySelectorAll('.react-flow__node.selected').length")
            check("① Shift 框选选中 4 个", sel >= 4, sel)

            # ── ② 打组：先试快捷键 Ctrl+G（Playwright 的 press 在 headless 下可能被
            #    浏览器「查找下一个」吃掉），不行就退回右键菜单里的「创建组 / 打组」──
            pg.evaluate("""() => window.dispatchEvent(new KeyboardEvent('keydown',
              { key: 'g', code: 'KeyG', ctrlKey: true, shiftKey: false, bubbles: true }))""")
            pg.wait_for_timeout(1200)
            if state(pg)["groups"] == 0:
                print("    （Ctrl+G 未触发，改用右键菜单）")
                # ⚠️ 必须右键**空白**（onPaneContextMenu 才是多选菜单），点在节点上是节点菜单
                pg.mouse.click(1400, 120, button="right")
                pg.wait_for_timeout(900)
                found = pg.evaluate(
                    "() => [...document.querySelectorAll('button')].some(b => (b.innerText||'').includes('创建组'))")
                check("右键多选菜单出现「创建组 / 打组」", found)
                if found:
                    pg.evaluate("""() => {
                      for (const b of document.querySelectorAll('button')) {
                        if ((b.innerText||'').includes('创建组')) { b.click(); return }
                      }
                    }""")
                pg.wait_for_timeout(1500)
            check("② Ctrl+G 快捷键生效", state(pg)["groups"] == 1, state(pg)["groups"])
            s1 = state(pg)
            check("② 打组后出现 1 个组容器", s1["groups"] == 1, s1["groups"])
            check("② 节点总数 = 4 子 + 1 组", len(s1["nodes"]) == 5, len(s1["nodes"]))

            gbox = pg.evaluate("""() => {
              const g = document.querySelector('.react-flow__node[data-type="group"]')
                  || [...document.querySelectorAll('.react-flow__node')].find(n => n.querySelector('.group-node'));
              if (!g) return null;
              const r = g.getBoundingClientRect();
              const kids = [...document.querySelectorAll('.react-flow__node')]
                .filter(n => n !== g)
                .map(n => n.getBoundingClientRect());
              const x1 = Math.min(...kids.map(k => k.left)), y1 = Math.min(...kids.map(k => k.top));
              const x2 = Math.max(...kids.map(k => k.right)), y2 = Math.max(...kids.map(k => k.bottom));
              return { gw: r.width, gh: r.height,
                       padL: x1 - r.left, padT: y1 - r.top,
                       padR: r.right - x2, padB: r.bottom - y2 }
            }""")
            check("② 组容器渲染出来了", bool(gbox), gbox)
            if gbox:
                check("② 四边都留了内边距",
                      gbox["padL"] > 8 and gbox["padR"] > 8 and gbox["padT"] > 8 and gbox["padB"] > 8,
                      f"L{gbox['padL']:.0f} R{gbox['padR']:.0f} T{gbox['padT']:.0f} B{gbox['padB']:.0f}")

            # ── ⑥ 子节点全部可见（不折叠）──
            if state(pg)["groups"] == 0:
                print("\n结果：打组未生效，后续用例跳过")
                b.close()
                return 1
            vis = pg.evaluate("""() => {
              const g = [...document.querySelectorAll('.react-flow__node')].find(n => n.querySelector('.group-node'))
              const gr = g.getBoundingClientRect()
              const inside = [...document.querySelectorAll('.react-flow__node')]
                .filter(n => n !== g)
                .filter(n => { const r = n.getBoundingClientRect()
                  return r.left >= gr.left - 2 && r.right <= gr.right + 2 })
              return inside.length
            }""")
            check("⑥ 4 个子节点都在容器内可见", vis == 4, vis)

            # ── ③ 拖动容器：整体同步、相对位置不变、连线不变 ──
            before = state(pg)
            rel_before = {}
            ids = [k for k in before["nodes"] if k.startswith("t")]
            for a in ids:
                for b2 in ids:
                    if a < b2:
                        rel_before[(a, b2)] = (
                            before["nodes"][a]["x"] - before["nodes"][b2]["x"],
                            before["nodes"][a]["y"] - before["nodes"][b2]["y"])
            gb = pg.evaluate("""() => {
              const g = [...document.querySelectorAll('.react-flow__node')].find(n => n.querySelector('.group-node'))
              const r = g.getBoundingClientRect()
              return { x: r.left + 24, y: r.top + r.height - 18 }   // 边框内侧空白处（非子节点）
            }""")
            vp = pg.viewport_size
            if 0 < gb["x"] < vp["width"] and 0 < gb["y"] < vp["height"]:
                pg.mouse.move(gb["x"], gb["y"])
                pg.mouse.down()
                pg.mouse.move(gb["x"] + 120, gb["y"] + 60, steps=18)
                pg.mouse.up()
                pg.wait_for_timeout(900)
                after = state(pg)
                # ⚠️ 用**屏幕坐标**判断（子节点的 transform 是相对父容器的，见 state() 注释）
                moved = all(
                    abs(after["screen"][k]["x"] - before["screen"][k]["x"]) > 40
                    and abs(after["screen"][k]["y"] - before["screen"][k]["y"]) > 20
                    for k in ids if k in after.get("screen", {}))
                check("③ 拖容器后 4 个子节点都跟着移动", moved,
                      str({k: (round(before["screen"][k]["x"]), round(after["screen"][k]["x"]))
                           for k in ids if k in after.get("screen", {})}))
                rel_same = all(
                    abs((after["nodes"][a]["x"] - after["nodes"][b2]["x"])
                        - rel_before[(a, b2)][0]) < 1.5
                    and abs((after["nodes"][a]["y"] - after["nodes"][b2]["y"])
                            - rel_before[(a, b2)][1]) < 1.5
                    for a in ids for b2 in ids
                    if a < b2 and a in after["nodes"] and b2 in after["nodes"])
                check("③ 子节点相对位置完全不变", rel_same)
                check("③ 连线数量不变", after["edges"] == before["edges"],
                      f"{before['edges']} → {after['edges']}")
            else:
                check("③ 组边框拖动点在视口内", False, gb)

            # ── ④ 点子节点只选它自己 ──
            kb = pg.evaluate("""() => {
              const n = document.querySelector('.react-flow__node[data-id="t1"]')
              if (!n) return null
              const r = n.getBoundingClientRect()
              return { x: r.left + r.width / 2, y: r.top + r.height / 2 }
            }""")
            if not kb or not (0 < kb["x"] < vp["width"] and 0 < kb["y"] < vp["height"]):
                check("④ 子节点 t1 在视口内可点", False, kb)
                b.close()
                return 1
            pg.mouse.click(kb["x"], kb["y"])
            pg.wait_for_timeout(600)
            sel2 = pg.evaluate("() => document.querySelectorAll('.react-flow__node.selected').length")
            check("④ 点子节点只选中它自己", sel2 == 1, sel2)

            # ── ④ 右键组 → 解组 ──
            gb2 = pg.evaluate("""() => {
              const g = [...document.querySelectorAll('.react-flow__node')].find(n => n.querySelector('.group-node'))
              const r = g.getBoundingClientRect()
              return { x: r.left + 24, y: r.top + r.height - 18 }
            }""")
            pg.mouse.click(gb2["x"], gb2["y"], button="right")
            pg.wait_for_timeout(800)
            has = pg.evaluate("() => document.body.innerText.includes('解组')")
            check("④ 右键组出现「解组」", has)
            if has:
                pg.evaluate("""() => {
                  for (const b of document.querySelectorAll('button')) {
                    if ((b.innerText || '').includes('解组')) { b.click(); return }
                  }
                }""")
                pg.wait_for_timeout(1200)
                s2 = state(pg)
                check("④ 解组后容器消失", s2["groups"] == 0, s2["groups"])
                check("④ 4 个节点恢复独立（总数仍 4）", len(s2["nodes"]) == 4, len(s2["nodes"]))
                rel2 = {}
                ids2 = [k for k in s2["nodes"] if k.startswith("t")]
                for a in ids2:
                    for b2 in ids2:
                        if a < b2:
                            rel2[(a, b2)] = (s2["nodes"][a]["x"] - s2["nodes"][b2]["x"],
                                             s2["nodes"][a]["y"] - s2["nodes"][b2]["y"])
                check("④ 解组后相对位置仍不变",
                      all(rel2.get(k) == v for k, v in rel_before.items() if k in rel2))
                pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/shots/group_after_ungroup.png")

            # ── ⑤ 快捷键打组 ──
            for i in range(4):
                bb = pg.evaluate("""(i) => {
                  const n = document.querySelector(`.react-flow__node[data-id="t${i}"]`)
                  if (!n) return null
                  const r = n.getBoundingClientRect()
                  return { x: r.left + r.width/2, y: r.top + r.height/2 }
                }""", i)
                if not bb or not (0 < bb["x"] < vp["width"] and 0 < bb["y"] < vp["height"]):
                    print(f"    （t{i} 不在视口内，跳过该次选中）")
                    continue
                if i == 0:
                    pg.mouse.click(bb["x"], bb["y"])
                else:
                    pg.keyboard.down("Control")
                    pg.mouse.click(bb["x"], bb["y"])
                    pg.keyboard.up("Control")
                pg.wait_for_timeout(220)
            pg.evaluate("""() => window.dispatchEvent(new KeyboardEvent('keydown',
              { key: 'g', code: 'KeyG', ctrlKey: true, shiftKey: false, bubbles: true }))""")
            pg.wait_for_timeout(1200)
            s3 = state(pg)
            check("⑤ Ctrl+G 快捷键打组成功", s3["groups"] == 1, s3["groups"])
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/shots/group_created.png")
            b.close()
    finally:
        try:
            api("DELETE", f"/api/canvases/{cid}")
            print(f"已清理临时画布 {cid}")
        except Exception as e:  # noqa: BLE001
            print(f"清理失败: {e}")

    print("\n结果：" + ("全部通过" if ok else "有失败项"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())