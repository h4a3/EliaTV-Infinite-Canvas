"""验证「打开有节点的画布会抖动」是否解决（用户 2026-10-21）。

抖动定义：进入画布的**头 1.5 秒**内，视口(zoom/x/y)被改了多次
        —— 尤其是「先落到默认位置、再跳回上次位置」这种二次定位。

做法：rAF逐帧记录视口 + 节点包围盒的**屏幕**位置，
     然后算「整屏位移」—— 直接对应肉眼看到的画面有没有晃。

跑法：.venv/Scripts/python.exe tools/probe_open_jitter.py
"""
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

SAMPLER = """
() => {
  window.__j = [];
  const t0 = performance.now();
  const loop = () => {
    const vpe = document.querySelector('.react-flow__viewport');
    if (vpe) {
      const m = new DOMMatrixReadOnly(getComputedStyle(vpe).transform);
      const n0 = document.querySelector('.react-flow__node .canvas-node');
      let bx = null, by = null, n = 0;
      document.querySelectorAll('.react-flow__node .canvas-node').forEach((c) => {
        const r = c.getBoundingClientRect();
        if (bx === null) { bx = r.left; by = r.top; }
        n++;
      });
      window.__j.push([
        Math.round(performance.now() - t0),
        +m.a.toFixed(4), +m.e.toFixed(1), +m.f.toFixed(1),
        bx === null ? null : +bx.toFixed(1),
        by === null ? null : +by.toFixed(1),
        n,
      ]);
    }
    if (performance.now() - t0 < 2000) requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}
"""


def check(cid: str, label: str, saved_vp) -> int:
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True, args=["--no-sandbox"])
        pg = br.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/")
        pg.wait_for_timeout(3000)
        pg.evaluate(SAMPLER)
        pg.evaluate(f"() => {{ location.hash = '#/c/{cid}?t={int(time.time() * 1000)}' }}")
        pg.wait_for_selector(".react-flow__node", timeout=25000)
        pg.wait_for_timeout(2500)
        fr = pg.evaluate("() => { const d = window.__j || []; window.__j = null; return d }")
        pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tools/jitter_{cid[:6]}.png")
        br.close()

    if not fr:
        print(f"!! {label}: 没采到帧")
        return 2
    with_nodes = [f for f in fr if f[5] is not None]
    if not with_nodes:
        print(f"!! {label}: 没采到节点")
        return 2

    first = with_nodes[0]
    print(f"\n=== {label}（保存的视口 {saved_vp}）")
    print(f"  首个有节点的帧 t={first[0]}ms：zoom={first[1]} x={first[2]} y={first[3]}")
    print(f"  首帧第一个节点屏幕位置：({first[4]}, {first[5]})，节点数 {first[6]}")

    # 视口变化点
    chg = []
    for i in range(1, len(fr)):
        a, b = fr[i - 1], fr[i]
        d = max(abs(b[1] - a[1]), abs(b[2] - a[2]), abs(b[3] - a[3]))
        if d > 0.01:
            chg.append((fr[i][0], a[1:], b[1:], d))
    print(f"  视口变化 {len(chg)} 次：")
    for t, a, b, d in chg[:8]:
        print(f"    t={t:>5}ms  zoom {a[0]}→{b[0]}  x {a[1]}→{b[1]}  y {a[2]}→{b[2]}")

    # 画面位移（节点首节点的屏幕坐标变化）—— 最贴近肉眼
    scr = [(f[0], f[4], f[5]) for f in with_nodes if f[4] is not None]
    jumps = []
    for i in range(1, len(scr)):
        d = max(abs(scr[i][1] - scr[i - 1][1]), abs(scr[i][2] - scr[i - 1][2]))
        if d > 1.0:
            jumps.append((scr[i][0], round(d, 1)))
    print(f"  画面明显位移（>1px）{len(jumps)} 次：{jumps[:8]}")
    ok = len(chg) <= 1 and len(jumps) == 0
    print(f"  → {'OK（无二次定位，画面不晃）' if ok else '仍有抖动'}")
    return 0 if ok else 1


def main() -> int:
    import httpx
    api = httpx.Client(trust_env=False, base_url=BASE, timeout=20)
    bad = 0
    for cid in ("d11ea02b04e9", "4ceda4f6f551", "3a0888c3b030"):
        g = api.get(f"/api/canvases/{cid}/graph").json()
        vp = (g.get("viewport") or {})
        name = (api.get("/api/canvases").json()["canvases"][0] and "")
        nm = next((c["name"] for c in api.get("/api/canvases").json()["canvases"]
                   if c["id"] == cid), cid)
        r = check(cid, f"{nm}（{len(g.get('nodes') or [])} 节点）",
                  f"zoom={vp.get('zoom')}, x={round(vp.get('x', 0), 1)}, y={round(vp.get('y', 0), 1)}")
        bad += r
    print()
    print("判定:", "全部通过" if bad == 0 else f"{bad} 个画布仍抖动")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())