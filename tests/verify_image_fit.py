# -*- coding: utf-8 -*-
"""验证「图片节点里上传的图片和节点完全贴合」。

用户报的问题：上传的图片和节点不对齐 —— 竖图左右各空掉一大截，
图片下面还留一条空卡，和「风格库/生成」的图片节点长得完全不一样。

根因（两处叠加）：
  1. `<img>` 的 aspect-ratio 一律用「所选比例」（新建节点时是默认 16:9），
     于是任何非 16:9 的图都被 object-contain 在框里留黑边；
  2. onLoad 只写 data.width、不写 data.height，卡片一直保持 minHeight 320。

断言：
  · 上传 3:2 / 2:3 / 1:1 → object-contain 的留白 padX == padY == 0，且图片框底到卡片底 ≤4px
  · aspect-ratio 用的是**原图比例**
  · 用户选过比例的节点（meta.sizedByRatio=true，即风格库/生成路径）重新加载时**不被改**
  · 贴合后的 width/height 会落到服务端（刷新不反弹）

⚠️ 每种比例都用**全新的画布**：后端的全量图保存有「新值 width/height 为 null 时
   保留库里旧值」的保护，在同一个画布上连着测会把上一例的尺寸带过来，
   量出来的「底部空条」是假的（第一版测试就栽在这上面）。

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。
"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"

MEASURE = """() => {
  const el = document.querySelector('.react-flow__node[data-id="img1"]')
  if (!el) return { err: 'no node' }
  const img = el.querySelector('.node-media img')
  const card = el.querySelector('.canvas-node')
  const media = el.querySelector('.node-media')
  const R = (e) => { const b = e.getBoundingClientRect()
    return { t: +b.top.toFixed(1), h: +b.height.toFixed(1), w: +b.width.toFixed(1) } }
  const out = { card: R(card) }
  if (!img) { out.noImg = true; return out }
  out.media = R(media)
  out.img = R(img)
  out.aspect = getComputedStyle(img).aspectRatio
  const nw = img.naturalWidth, nh = img.naturalHeight
  out.natural = [nw, nh]
  const s = Math.min(out.img.w / nw, out.img.h / nh)
  out.padX = +((out.img.w - nw * s) / 2).toFixed(1)
  out.padY = +((out.img.h - nh * s) / 2).toFixed(1)
  // 图片框底 → 卡片底的空隙（理想 = 卡片 1px 下边框）
  out.bottomGap = +((out.card.t + out.card.h) - (out.media.t + out.media.h)).toFixed(1)
  return out
}"""


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def new_canvas(meta: dict | None = None, w=None, h=None) -> str:
    cid = api("POST", "/api/canvases", {"name": "图片贴合验证（可删）"})["id"]
    put_node(cid, meta, w, h)
    return cid


def put_node(cid: str, meta: dict | None, w, h, file_id=None):
    api("PUT", f"/api/canvases/{cid}/graph", {
        "nodes": [{"id": "img1", "type": "image", "position": {"x": 120, "y": 100},
                   "data": {"title": "img1", "content": "", "fileId": file_id,
                            "meta": meta or {}, "width": w, "height": h}}],
        "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [],
        "baseRevision": api("GET", f"/api/canvases/{cid}/graph")["revision"]})


CASES = [
    ("_up_landscape_3x2.png", "3:2 横图 1500x1000", 1.5),
    ("_up_portrait_2x3.png", "2:3 竖图 800x1200", 800 / 1200),
    ("_up_square.png", "1:1 方图 1200x1200", 1.0),
]


def main():
    ok = True
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))

        # ── 用例 1~3：上传三种比例的图 → 必须完全贴合 ──────────────────
        for fname, label, want_ratio in CASES:
            cid = new_canvas()
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".react-flow__node[data-id='img1']", timeout=20000)
            time.sleep(1.1)
            pg.set_input_files(".react-flow__node[data-id='img1'] input[type=file]",
                               f"E:/EliaTV-Infinite-Canvas/tests/{fname}")
            time.sleep(1.9)
            m = pg.evaluate(MEASURE)
            fits = m["padX"] <= 0.5 and m["padY"] <= 0.5
            tight = m["bottomGap"] <= 4
            got = [int(x) for x in m["aspect"].split("/")]
            ratio_ok = abs(got[0] / got[1] - want_ratio) < 0.01
            print(f"用例 {label}: 卡片 {m['card']['w']}x{m['card']['h']} 图片框 {m['img']['w']}x{m['img']['h']} "
                  f"aspectRatio={m['aspect']} 原图 {m['natural'][0]}x{m['natural'][1]}")
            print(f"      留白 左右 {m['padX']}px / 上下 {m['padY']}px {'✓ 完全贴合' if fits else '✗ 有黑边'}；"
                  f"图片框底到卡片底 {m['bottomGap']}px {'✓' if tight else '✗ 有空条'}；"
                  f"比例 {'✓' if ratio_ok else '✗'}")
            if not (fits and tight and ratio_ok):
                ok = False
            time.sleep(1.5)
            n = next((x for x in api("GET", f"/api/canvases/{cid}/graph")["nodes"]
                      if x["id"] == "img1"), None)
            persisted = bool(n and n["data"].get("width") and n["data"].get("height"))
            print(f"      尺寸落库 width={n['data'].get('width') if n else None} "
                  f"height={n['data'].get('height') if n else None} {'✓' if persisted else '✗ 没写 height'}")
            if not persisted:
                ok = False
            api("DELETE", f"/api/canvases/{cid}")

        # ── 用例 4：用户选过比例的节点（风格库/生成）重新加载时不能被改 ──
        #  做法：先传一张竖图（会被贴合），再手工把它标成「按 16:9 定尺寸」，
        #  然后**只重新加载页面、不再上传** —— onLoad 的守护分支应当保持 16:9。
        cid = new_canvas()
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".react-flow__node[data-id='img1']", timeout=20000)
        time.sleep(1.1)
        pg.set_input_files(".react-flow__node[data-id='img1'] input[type=file]",
                           "E:/EliaTV-Infinite-Canvas/tests/_up_portrait_2x3.png")
        time.sleep(1.9)
        fid = next((x["data"].get("fileId") for x in api("GET", f"/api/canvases/{cid}/graph")["nodes"]
                    if x["id"] == "img1"), None)
        put_node(cid, {"sizedByRatio": True, "genRatio": "16:9"}, 574, 323, file_id=fid)
        pg.reload()
        pg.wait_for_selector(".react-flow__node[data-id='img1'] .node-media img", timeout=20000)
        time.sleep(1.6)
        m = pg.evaluate(MEASURE)
        kept = m["aspect"].replace(" ", "") == "16/9"
        size_kept = True
        n = next((x for x in api("GET", f"/api/canvases/{cid}/graph")["nodes"] if x["id"] == "img1"), None)
        if n:
            size_kept = n["data"].get("width") == 574 and n["data"].get("height") == 323
        print(f"用例 4 选过比例的节点（sizedByRatio + genRatio=16:9，装竖图）重新加载: "
              f"aspectRatio={m['aspect']} 图片框 {m['img']['w']}x{m['img']['h']} "
              f"节点尺寸 {n['data'].get('width')}x{n['data'].get('height') if n else '-'}")
        print(f"      {'✓ 比例与尺寸都没被改动' if kept and size_kept else '✗ 被原图比例覆盖了'}")
        if not (kept and size_kept):
            ok = False
        api("DELETE", f"/api/canvases/{cid}")

        app_errs = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app_errs else f"✗ 控制台报错: {app_errs[:3]}")
        if app_errs:
            ok = False
        browser.close()
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
