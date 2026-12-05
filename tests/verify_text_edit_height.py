# -*- coding: utf-8 -*-
"""验证文本节点「自己编写内容」区域高度固定 210（空内容 / 有内容都一样）。"""
import json
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

urllib.request.install_opener(build_opener(ProxyHandler({})))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "http://127.0.0.1:8100"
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
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


MEASURE = """() => {
  const box = document.querySelector('.node-body-editing > .relative');
  const card = document.querySelector('.canvas-node');
  if (!box) return null;
  const ta = document.querySelector('.edit-ta');
  // ⚠️ 必须用 offsetHeight（布局高度），不能用 getBoundingClientRect ——
  // 双击进编辑会把画布 setCenter 到 zoom=2，rect 全部翻倍（实测 210 被量成 420）。
  return {
    boxH: box.offsetHeight,
    boxW: box.offsetWidth,
    cardH: card ? card.offsetHeight : null,
    hasTa: !!ta,
    guide: !!document.querySelector('.edit-guide, .edit-guide-wrap'),
  };
}"""


def enter_edit(pg):
    rect = pg.evaluate("""() => {
      const el = document.querySelector('.react-flow__node .canvas-node');
      const r = el.getBoundingClientRect();
      return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
    }""")
    pg.mouse.dblclick(rect["x"], rect["y"])
    pg.wait_for_timeout(900)


def set_graph(pg, cid, graph):
    """先卸载页面再改库，然后重新打开。

    ⚠️ 不这么做会踩竞态：页面还在时 PUT，**旧页面的自动保存（400ms 防抖后写库）
    会把旧内容回写**，覆盖掉刚 PUT 的新数据 —— 表现为「写了 750 字，页面只显示 42 字」，
    看着像截断 bug（我为此白查一轮）。
    """
    pg.goto("about:blank")
    pg.wait_for_timeout(1200)          # 等离开前的保存请求落地
    api("PUT", f"/api/canvases/{cid}/graph", graph)
    pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
    pg.wait_for_selector(".react-flow__node", timeout=20000)
    pg.wait_for_timeout(1600)


def main():
    cid = api("POST", "/api/canvases", {"name": "__edit_h210__"})["id"]
    print(f"临时画布 {cid}")
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1440, "height": 900})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.evaluate("localStorage.setItem('ic-theme','dark')")

            # 用例1：空内容文本节点
            set_graph(pg, cid, {
                "nodes": [{"id": "nt1", "type": "text", "position": {"x": 200, "y": 150},
                           "data": {"title": "文本节点 1", "width": 320, "height": 210,
                                    "content": ""}}],
                "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
            })

            print("\n=== 空内容 → 进编辑 ===")
            # 走真实入口：点「自己编写内容」（双击在「从没开动过」时只选中、不进编辑，
            # 那是产品既定行为，用它测会假失败）
            btn = pg.evaluate("""() => {
              const b = [...document.querySelectorAll('.try-item')]
                .find(x => (x.innerText || '').includes('自己编写内容'));
              if (!b) return null;
              const r = b.getBoundingClientRect();
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
            }""")
            check("「自己编写内容」入口存在", bool(btn), btn)
            if btn:
                pg.mouse.click(btn["x"], btn["y"])
                pg.wait_for_timeout(900)
            m1 = pg.evaluate(MEASURE)
            check("进入编辑态", bool(m1), m1)
            if m1:
                check("编辑区高度 = 210", abs(m1["boxH"] - 210) < 1.5, m1["boxH"])

            # 用例2：有内容（重新打开）
            set_graph(pg, cid, {
                "nodes": [{"id": "nt1", "type": "text", "position": {"x": 200, "y": 150},
                           "data": {"title": "文本节点 1", "width": 320, "height": 210,
                                    "content": "一只橘猫在窗台上伸懒腰。\n\n" * 3,
                                    "meta": {"touched": True}}}],
                "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
            })
            print("\n=== 有内容 → 进编辑 ===")
            enter_edit(pg)
            m2 = pg.evaluate(MEASURE)
            check("进入编辑态", bool(m2), m2)
            if m2:
                check("编辑区高度仍 = 210", abs(m2["boxH"] - 210) < 1.5, m2["boxH"])
                check("有内容时显示输入框", m2["hasTa"])

            # ── 用例 3：显示态（非编辑）长内容 —— 卡片也必须 210、内部滚动 ──
            print("\n=== 显示态：长内容不该把卡片撑长 ===")
            long_text = "一只橘猫在窗台上伸懒腰，晨光斜射，镜头缓慢推近。\n" * 30
            print(f"  写入内容长度: {len(long_text)}")
            set_graph(pg, cid, {
                "nodes": [{"id": "nt1", "type": "text", "position": {"x": 200, "y": 150},
                           "data": {"title": "文本节点 1", "width": 320, "height": 320,
                                    "content": long_text, "meta": {"touched": True}}}],
                "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
            })
            g3 = api("GET", f"/api/canvases/{cid}/graph")
            n3 = [n for n in (g3.get("nodes") or []) if n["id"] == "nt1"]
            got = (n3[0]["data"].get("content") if n3 else "") or ""
            print(f"  库里读回长度: {len(got)}")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(1600)
            m3 = pg.evaluate("""() => {
              const card = document.querySelector('.canvas-node');
              const body = card && card.querySelector('.node-body');
              const view = body && body.querySelector('.flex-1');
              return card ? {
                cardH: card.offsetHeight,
                bodyH: body ? body.offsetHeight : null,
                viewH: view ? view.clientHeight : null,
                scrollH: view ? view.scrollHeight : null,
                cls: view ? view.className : null,
                txtLen: view ? (view.innerText || '').length : null,
                scrollable: view ? (view.scrollHeight > view.clientHeight + 2) : null,
                hasOverflow: view ? getComputedStyle(view).overflowY : null,
                minH: view ? getComputedStyle(view).minHeight : null,
              } : null;
            }""")
            check("长内容节点渲染出来", bool(m3), m3)
            if m3:
                check("卡片高度 = 210（不被长文撑长）", abs(m3["cardH"] - 210) < 1.5,
                      m3["cardH"])
                check("内容区可内部滚动", m3["scrollable"] is True, m3)
                # 滚轮要真的滚内容，而不是把画布缩放掉（React Flow 默认 zoomOnScroll）
                pos = pg.evaluate("""() => {
                  const v = document.querySelector('.node-body .flex-1');
                  const r = v.getBoundingClientRect();
                  return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
                }""")
                zoom0 = pg.evaluate(
                    "() => document.querySelector('.react-flow__viewport')"
                    ".style.transform")
                pg.mouse.move(pos["x"], pos["y"])
                pg.mouse.wheel(0, 400)
                pg.wait_for_timeout(500)
                st = pg.evaluate(
                    "() => { const v = document.querySelector('.node-body .flex-1');"
                    " return v ? v.scrollTop : -1; }")
                zoom1 = pg.evaluate(
                    "() => document.querySelector('.react-flow__viewport')"
                    ".style.transform")
                check("滚轮滚的是内容（scrollTop > 0）", st > 0, st)
                check("滚轮没有缩放画布", zoom0 == zoom1, f"{zoom0} vs {zoom1}")

            # ── 用例 4：默认状态（没点过「自己编写内容」）→ 正方形 320 ──
            print("\n=== 默认状态：正方形 320×320 ===")
            set_graph(pg, cid, {
                "nodes": [{"id": "nt1", "type": "text", "position": {"x": 200, "y": 150},
                           "data": {"title": "文本节点 1", "width": 320, "height": 320,
                                    "content": ""}}],
                "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
            })
            m4 = pg.evaluate("""() => {
              const card = document.querySelector('.canvas-node');
              const empty = card && card.querySelector('.node-empty');
              return card ? {
                cardH: card.offsetHeight,
                cardW: card.offsetWidth,
                emptyH: empty ? empty.offsetHeight : null,
                scrollH: empty ? empty.scrollHeight : null,
                overY: empty ? getComputedStyle(empty).overflowY : null,
              } : null;
            }""")
            check("空节点渲染出来", bool(m4), m4)
            if m4:
                check("默认状态高度 = 320（正方形）", abs(m4["cardH"] - 320) < 1.5,
                      m4["cardH"])
                check("宽度同为 320（确实是正方形）",
                      abs((m4.get("cardW") or 0) - 320) < 2, m4.get("cardW"))
                # 内容比 210 高是正常的（四个入口 + 图标），要求的是**可滚动**而不是被裁
                check("空节点内容未被裁掉",
                      m4["overY"] == "auto" and m4["scrollH"] <= m4["emptyH"] + 2, m4)

            # ── 用例 5：点「自己编写内容」→ 高度收成 210 ──
            print("\n=== 点「自己编写内容」后 → 210 ===")
            btn5 = pg.evaluate("""() => {
              const b = [...document.querySelectorAll('.try-item')]
                .find(x => (x.innerText || '').includes('自己编写内容'));
              if (!b) return null;
              const r = b.getBoundingClientRect();
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
            }""")
            check("入口存在", bool(btn5), btn5)
            if btn5:
                pg.mouse.click(btn5["x"], btn5["y"])
                pg.wait_for_timeout(900)
            m5 = pg.evaluate("""() => {
              const card = document.querySelector('.canvas-node');
              return card ? { cardH: card.offsetHeight, cardW: card.offsetWidth } : null;
            }""")
            check("进入编辑后高度 = 210", bool(m5) and abs(m5["cardH"] - 210) < 1.5, m5)
            b.close()
    finally:
        try:
            api("DELETE", f"/api/canvases/{cid}")
            print(f"已清理临时画布 {cid}")
        except Exception as e:  # noqa: BLE001
            print(f"清理失败: {e}")

    print("\n结果：" + ("全部通过" if ok else "有失败项"))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
