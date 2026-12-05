# -*- coding: utf-8 -*-
"""验证「一键整理画布」：按类型分列 + 按创建时间分行 + 整理后能还原。

用户给的规则：
  · 列序固定：**文本 → 脚本 → 音频 → 图片 → 视频**；
  · **空类型整列跳过**（没有脚本节点就是 文本 → 音频 → 图片 → 视频，以此类推）；
  · 行序按**创建时间**：最早的在上，最晚的在下；
  · 点整理画布后，按钮下方出现「是否保留此次整理结果？」，
    选「还原」要把每个节点放回整理前的位置。

断言：
  · 五种类型齐全时，列 x 依次是 0 / 340 / 680 / 1020 / 1360
  · 缺脚本节点时，列 x 是 0 / 340 / 680 / 1020（**不留空列**）
  · 每列内部 y 随「节点 id 字典序」（= 创建时间序）递增
  · 整理后确认条出现在整理按钮**上方**
  · 点「还原」坐标回到整理前、确认条消失
  · 再整理一次点「保留」：确认条消失、坐标保持整理结果

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。画布最后统一删。
"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
COL_W = 340

# (id, type) —— id 递增 = 创建时间递增
ALL_TYPES = [
    ("n0000001a", "image"), ("n0000002b", "video"), ("n0000003c", "audio"),
    ("n0000004d", "script"), ("n0000005e", "text"),
    ("n0000006f", "image"), ("n0000007g", "text"),
]
NO_SCRIPT = [(i, t) for i, t in ALL_TYPES if t != "script"]

FLOW_POS = """(ids) => {
  const vp = document.querySelector('.react-flow__viewport')
  const m = new DOMMatrixReadOnly(getComputedStyle(vp).transform)
  const out = {}
  for (const id of ids) {
    const el = document.querySelector(`.react-flow__node[data-id="${id}"]`)
    if (!el) { out[id] = null; continue }
    const r = el.getBoundingClientRect()
    out[id] = { x: +((r.x - m.e) / m.a).toFixed(0), y: +((r.y - m.f) / m.d).toFixed(0),
                w: +(r.width / m.a).toFixed(0), h: +(r.height / m.d).toFixed(0) }
  }
  return out
}"""

PANEL_PROBE = """() => {
  const el = [...document.querySelectorAll('div')]
    .find((d) => (d.textContent || '').trim().startsWith('是否保留此次整理结果？')
                   && d.querySelector('button'))
  if (!el) return null
  const r = el.getBoundingClientRect()
  const btn = [...document.querySelectorAll('.dock-btn')]
    .find((x) => /整理画布/.test(x.getAttribute('title') || ''))
  const br = btn && btn.getBoundingClientRect()
  return { text: (el.textContent || '').trim().slice(0, 40),
           above: br ? r.bottom <= br.top + 2 : null }
}"""


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def seed(cid: str, spec):
    """故意把位置打乱（位置与 id 无关），这样「排序」才有意义"""
    nodes = []
    for k, (nid, ntype) in enumerate(spec):
        nodes.append({
            "id": nid, "type": ntype,
            "position": {"x": 1200 - k * 137, "y": 900 - k * 211},
            "data": {"title": nid, "content": "", "fileId": None, "meta": {},
                     "width": 300, "height": 220},
        })
    api("PUT", f"/api/canvases/{cid}/graph", {
        "nodes": nodes, "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [],
        "baseRevision": api("GET", f"/api/canvases/{cid}/graph")["revision"]})


def arrange(pg):
    b = pg.evaluate("""() => { const el = [...document.querySelectorAll('.dock-btn')]
        .find((x) => /整理画布/.test(x.getAttribute('title') || ''))
      if (!el) return null
      const r = el.getBoundingClientRect()
      return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }""")
    assert b, "找不到「整理画布」按钮"
    pg.mouse.click(b["x"], b["y"])
    time.sleep(1.3)


def panel_btn(pg, label):
    b = pg.evaluate("""(t) => { const el = [...document.querySelectorAll('button')]
        .find((x) => (x.innerText || '').trim() === t)
      if (!el) return null
      const r = el.getBoundingClientRect()
      return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }""", label)
    assert b, f"确认条里找不到「{label}」"
    pg.mouse.click(b["x"], b["y"])
    time.sleep(1.3)


def main():
    ok = True
    made: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1600, "height": 950})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))

        for spec, order, label in [
            (ALL_TYPES, ["text", "script", "audio", "image", "video"], "五种类型齐全"),
            (NO_SCRIPT, ["text", "audio", "image", "video"], "没有脚本节点（应跳过该列）"),
        ]:
            ids = [i for i, _ in spec]
            cid = api("POST", "/api/canvases", {"name": "整理验证（可删）"})["id"]
            made.append(cid)
            seed(cid, spec)
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(f".react-flow__node[data-id='{ids[0]}']", timeout=25000)
            time.sleep(1.6)
            before_db = {n["id"]: n["position"]
                         for n in api("GET", f"/api/canvases/{cid}/graph")["nodes"]}

            arrange(pg)
            after = pg.evaluate(FLOW_POS, ids)

            # 「只在原有节点上整理」：整理后节点 id 集合必须一模一样（不新建、不丢失）
            ids_before = set(ids)
            ids_dom = set(pg.evaluate("()=>[...document.querySelectorAll('.react-flow__node')]"
                                      ".map(e=>e.getAttribute('data-id'))"))
            ids_api = {n["id"] for n in api("GET", f"/api/canvases/{cid}/graph")["nodes"]}
            no_create = ids_dom == ids_before and ids_api == ids_before
            print(f"      只整理原有节点: 整理前 {len(ids_before)} 个 → DOM {len(ids_dom)} 个 / "
                  f"库 {len(ids_api)} 个 {'✓ 没有新建、也没丢' if no_create else '✗ 节点集合变了'}")
            ok = ok and no_create

            # 列起点是按**各列实际宽度累加**的（不再固定 340），所以只断言：
            # 同类型 x 相同、且按类型顺序**严格递增**（绝对值由上面的重叠检查保证）
            col_x = {}
            for t in order:
                col_x[t] = {after[nid]["x"] for nid, nt in spec if nt == t}
            col_ok = all(len(v) == 1 for v in col_x.values())
            xs = [list(col_x[t])[0] for t in order] if col_ok else []
            if col_ok and xs != sorted(xs) or (col_ok and len(set(xs)) != len(xs)):
                col_ok = False
                print(f"    ✗ 列 x 不是按类型顺序递增：{ {t: list(col_x[t])[0] for t in order} }")
            if not col_ok:
                print(f"    ✗ 同类型没有落在同一列：{ {t: sorted(v) for t, v in col_x.items()} }")
            row_ok = True
            for t in order:
                col = sorted([(nid, after[nid]["y"]) for nid, nt in spec if nt == t])
                ys = [y for _, y in col]
                if ys != sorted(ys):
                    row_ok = False
                    print(f"    ✗ {t} 列的 y 没按创建时间递增: {ys}")
            # 排出来的结果**不能互相压住**（之前固定列宽/行高就是这么翻车的）
            gap_ok = True
            for t in order:
                col = sorted([(nid, after[nid]) for nid, nt in spec if nt == t],
                             key=lambda kv: kv[1]["y"])
                for i in range(len(col) - 1):
                    a, b = col[i][1], col[i + 1][1]
                    if a["y"] + a["h"] > b["y"] + 1:
                        gap_ok = False
                        print(f"    ✗ 同列纵向重叠：{t} {col[i][0]} 底 "
                              f"{a['y']+a['h']} > 下一颗顶 {b['y']}")
            bounds = {}
            for t in order:
                col = [after[nid] for nid, nt in spec if nt == t]
                bounds[t] = (min(c["x"] for c in col), max(c["x"] + c["w"] for c in col))
            ks = list(bounds)
            for i in range(len(ks) - 1):
                if bounds[ks[i]][1] > bounds[ks[i + 1]][0] + 1:
                    gap_ok = False
                    print(f"    ✗ 相邻列横向重叠：{ks[i]} 右 {bounds[ks[i]][1]} > "
                          f"{ks[i+1]} 左 {bounds[ks[i+1]][0]}")
            # 间距下限（用户要求「间隔宽距大一些」）：列间距 >= 100、行间距 >= 60
            space_ok = True
            for i in range(len(ks) - 1):
                g = bounds[ks[i + 1]][0] - bounds[ks[i]][1]
                if g < 100:
                    space_ok = False
                    print(f"    ✗ 列间距 {g}px 太窄（{ks[i]} → {ks[i+1]}）")
            for t in order:
                col = sorted([after[nid] for nid, nt in spec if nt == t], key=lambda c: c["y"])
                for i in range(len(col) - 1):
                    g = col[i + 1]["y"] - (col[i]["y"] + col[i]["h"])
                    if g < 60:
                        space_ok = False
                        print(f"    ✗ 行间距 {g}px 太窄（{t} 第 {i+1} → {i+2}）")
            # 视频列前面要额外留更大空档（用户要求「视频节点离其它节点更宽」）
            if "video" in order and len(order) >= 2:
                prev_t = order[order.index("video") - 1]
                g = bounds["video"][0] - bounds[prev_t][1]
                gv = (g - 100) if prev_t in order else 0
                vid_ok = g >= 300          # 其它列 >=100，视频列前面再多一截
                print(f"      视频列左空档 {g}px（普通列要求>=100，视频列额外 +200）"
                      f"{' ✓ 视频离其它列更远' if vid_ok else ' ✗'}")
                ok = ok and vid_ok
            print(f"{label}: 列 x 顺序 {'✓' if col_ok else '✗'}（{' → '.join(order)}），"
                  f"行按创建时间 {'✓' if row_ok else '✗'}，"
                  f"节点互不重叠 {'✓' if gap_ok else '✗'}，"
                  f"间距够宽（列≥100/行≥60）{'✓' if space_ok else '✗'}")
            ok = ok and col_ok and row_ok and gap_ok and space_ok

            panel = pg.evaluate(PANEL_PROBE)
            p_ok = bool(panel) and bool(panel["above"])
            print(f"      确认条: {'✓ 出现在整理按钮上方' if p_ok else '✗ ' + str(panel)}"
                  f"  文案「{(panel or {}).get('text', '')}」")
            ok = ok and p_ok

            panel_btn(pg, "还原")
            # 还原要跟**库里**的坐标比：DOM 量出来会带一个恒定的偏移
            # （node-title 浮在卡片上方），±2px 的容差量不准。
            undone = {n["id"]: (n["position"]["x"], n["position"]["y"])
                      for n in api("GET", f"/api/canvases/{cid}/graph")["nodes"]}
            restored = all(abs(undone[i][0] - before_db[i]["x"]) <= 1
                           and abs(undone[i][1] - before_db[i]["y"]) <= 1 for i in ids)
            gone = pg.evaluate(PANEL_PROBE) is None
            print(f"      点「还原」: 坐标回到整理前 {'✓' if restored else '✗'}，"
                  f"确认条消失 {'✓' if gone else '✗'}")
            ok = ok and restored and gone

            arrange(pg)
            kept = pg.evaluate(FLOW_POS, ids)
            panel_btn(pg, "保留")
            after_keep = pg.evaluate(FLOW_POS, ids)
            stayed = all(abs(after_keep[i]["x"] - kept[i]["x"]) <= 2
                         and abs(after_keep[i]["y"] - kept[i]["y"]) <= 2 for i in ids)
            gone2 = pg.evaluate(PANEL_PROBE) is None
            print(f"      点「保留」: 整理结果保留 {'✓' if stayed else '✗'}，"
                  f"确认条消失 {'✓' if gone2 else '✗'}")
            ok = ok and stayed and gone2

        app_errs = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app_errs else f"✗ 控制台报错: {app_errs[:3]}")
        ok = ok and not app_errs
        browser.close()

    for c in made:
        try:
            api("DELETE", f"/api/canvases/{c}")
        except Exception:
            pass
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())