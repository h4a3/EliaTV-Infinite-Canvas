"""实测：对齐偏差到底来自哪里（用户 2026-10-21「网格吸附对齐还差一点完整对齐」）。

怀疑：节点根元素用 `minHeight: d.height`，内容撑高后**实际渲染高度 > data.height**，
     而对齐算法（canvas/alignment.ts）用的是 data.height
     → 底边差 = 实际高 - data.height，肉眼就是「差一点」。
     参考线画在 data.height 算出的目标边上 → 线在那里、节点差一点。

跑法：.venv/Scripts/python.exe tools/probe_align_gap.py
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "d11ea02b04e9"    # 「画布 2026/10/21」：29 个节点，类型齐全

# 每个节点：data 里的宽高 vs DOM 实测宽高（换算回 flow 坐标）
PROBE = """
() => {
  const vpEl = document.querySelector('.react-flow__viewport');
  const m = new DOMMatrixReadOnly(getComputedStyle(vpEl).transform);
  const z = m.a || 1;
  const rows = [];
  document.querySelectorAll('.react-flow__node').forEach((n) => {
    const card = n.querySelector('.canvas-node, .group-node');
    if (!card) return;
    const r = card.getBoundingClientRect();
    rows.push({
      id: n.getAttribute('data-id'),
      // DOM 实测（screen px）
      domW: +(r.width / z).toFixed(2),
      domH: +(r.height / z).toFixed(2),
      domTop: +((r.top - m.f) / z).toFixed(2),
      domLeft: +((r.left - m.e) / z).toFixed(2),
    });
  });
  return { zoom: +z.toFixed(4), rows };
}
"""


def main() -> int:
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    g = api.get(f"/api/canvases/{CANVAS}/graph").json()
    data_by_id = {}
    for n in g.get("nodes") or []:
        d = n.get("data") or {}
        data_by_id[n["id"]] = {
            "type": n.get("type"),
            "x": round((n.get("position") or {}).get("x", 0), 2),
            "y": round((n.get("position") or {}).get("y", 0), 2),
            "w": d.get("width"),
            "h": d.get("height"),
        }

    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/#/c/{CANVAS}?t={int(time.time() * 1000)}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(3500)
        res = pg.evaluate(PROBE)
        br.close()

    print(f"画布 {CANVAS}  zoom={res['zoom']}  节点 {len(res['rows'])}\n")
    hdr = f"{'type':<8}{'data.w':>8}{'dom.w':>8}{'Δw':>7}   {'data.h':>8}{'dom.h':>8}{'Δh':>8}   {'pos.y':>9}{'dom.y':>9}{'Δtop':>7}"
    print(hdr)
    print("-" * len(hdr))
    bad = 0
    for row in res["rows"]:
        d = data_by_id.get(row["id"])
        if not d:
            continue
        dw = d["w"] or 0
        dh = d["h"] or 0
        ddx = row["domW"] - dw
        ddy = row["domH"] - dh
        dtop = row["domTop"] - d["y"]
        flag = ""
        if abs(ddy) > 1 or abs(ddx) > 1 or abs(dtop) > 1:
            flag = "  ←"
            bad += 1
        print(f"{str(d['type']):<8}{dw:>8.0f}{row['domW']:>8.1f}{ddx:>7.1f}   "
              f"{dh:>8.0f}{row['domH']:>8.1f}{ddy:>8.1f}   {d['y']:>9.1f}{row['domTop']:>9.1f}{dtop:>7.1f}{flag}")
    print()
    print(f"共 {len(res['rows'])} 个节点，其中 {bad} 个 data 尺寸/位置与 DOM 实测不一致")
    print("Δh>0 → 实际比 data 高，底边对齐会偏；Δtop≠0 → 连顶边起点都不在 position 上")
    return 0


if __name__ == "__main__":
    sys.exit(main())