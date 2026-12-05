# -*- coding: utf-8 -*-
"""验证图片节点「放大查看」（全屏）一定把**整张图**完整展示出来。

用户报的现象：点开放大后，图按原始像素渲染、顶出屏幕（竖图上下被裁掉）。
根因：`.fs-img-panel` 只有 `max-height:88vh`、`height` 是 auto，
图片上的 `max-h-full`（= `max-height:100%`）以「auto 高度的父元素」为基准 = 没有约束。

断言（竖图 / 方图 / 横图 / 极端长条各来一遍）：
  · 放大层里图片的**渲染框完整落在视口内**（上下左右都不越界）
  · 渲染框的比例 == 图片自身比例（按比例缩放，不拉伸）
  · 渲染框落在面板内（面板 92vw × 84vh）
  · 面板之外没有溢出（`documentElement.scrollHeight` 不比视口大）
  · 关闭按钮与文件名都在视口内（别被顶到屏幕外）

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。画布最后统一删。
"""
import json
import sys
import time
import urllib.request

from PIL import Image
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CASES = [
    ((562, 900), "竖图 562x900"),
    ((1200, 1200), "方图 1200x1200"),
    ((1920, 1080), "横图 1920x1080"),
    ((2000, 300), "极端长条 2000x300"),
]

PROBE = """() => {
  const panel = document.querySelector('.fs-img-panel')
  const img = panel && panel.querySelector('img')
  if (!img) return { err: 'no img' }
  const r = img.getBoundingClientRect()
  const p = panel.getBoundingClientRect()
  const close = panel.querySelector('.fs-close-img')
  const cap = panel.querySelector('.fs-img-cap')
  const cr = close && close.getBoundingClientRect()
  const pr = cap && cap.getBoundingClientRect()
  return {
    img: { x: +r.x.toFixed(1), y: +r.y.toFixed(1), w: +r.width.toFixed(1), h: +r.height.toFixed(1) },
    panel: { w: +p.width.toFixed(1), h: +p.height.toFixed(1) },
    vw: innerWidth, vh: innerHeight,
    scrollH: document.documentElement.scrollHeight,
    closeIn: cr ? { y: +cr.y.toFixed(1), bottom: +cr.bottom.toFixed(1), x: +cr.x.toFixed(1) } : null,
    capIn: pr ? { y: +pr.y.toFixed(1), bottom: +pr.bottom.toFixed(1) } : null,
    fit: getComputedStyle(img).objectFit,
    nat: [img.naturalWidth, img.naturalHeight],
  }
}"""


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def upload_fixture(size) -> str:
    """直接调上传接口，拿到 fileId（省得走文件选择器）"""
    import io
    import urllib.request as ur
    buf = io.BytesIO()
    Image.new("RGB", size, (120, 140, 170)).save(buf, format="PNG")
    boundary = "----wbtest"
    head = (f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="_fs_{size[0]}x{size[1]}.png"\r\n'
            f"Content-Type: image/png\r\n\r\n").encode()
    tail = (f"\r\n--{boundary}\r\n"
            f'Content-Disposition: form-data; name="kind"\r\n\r\nimage\r\n'
            f"--{boundary}--\r\n").encode()
    body = head + buf.getvalue() + tail
    req = ur.Request(f"{BASE}/api/files", data=body,
                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with ur.urlopen(req) as r:
        return json.loads(r.read())["id"]


def main():
    ok = True
    made: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))

        for size, label in CASES:
            fid = upload_fixture(size)
            cid = api("POST", "/api/canvases", {"name": "放大验证（可删）"})["id"]
            made.append(cid)
            api("PUT", f"/api/canvases/{cid}/graph", {
                "nodes": [{"id": "img1", "type": "image", "position": {"x": 400, "y": 300},
                           "data": {"title": "img1", "content": "", "fileId": fid,
                                    "meta": {}, "width": 420, "height": 300}}],
                "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
                "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(".react-flow__node[data-id='img1']", timeout=25000)
            time.sleep(1.5)
            # 先选中（功能条/工具栏只在选中时出现），再点「预览」按钮
            nb = pg.evaluate("""() => { const r =
                document.querySelector('.react-flow__node[data-id="img1"]').getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height * 0.3 } }""")
            pg.mouse.click(nb["x"], nb["y"])
            time.sleep(0.8)
            btn = pg.evaluate("""() => {
              const b = [...document.querySelectorAll(
                '.react-flow__node[data-id="img1"] .img-toolbar button')]
              const hit = b.find((x) => (x.getAttribute('title') || '') === '预览')
              if (!hit) return null
              const r = hit.getBoundingClientRect()
              return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }""")
            if not btn:
                print(f"✗ {label}: 选中后仍找不到「预览」按钮")
                ok = False
                api("DELETE", f"/api/files/{fid}")
                continue
            pg.mouse.click(btn["x"], btn["y"])
            time.sleep(0.9)
            m = pg.evaluate(PROBE)
            if m.get("err"):
                print(f"✗ {label}: 放大层没出现（{m['err']}）")
                ok = False
                api("DELETE", f"/api/files/{fid}")
                continue
            im = m["img"]
            in_view = (im["x"] >= -1 and im["y"] >= -1
                       and im["x"] + im["w"] <= m["vw"] + 1
                       and im["y"] + im["h"] <= m["vh"] + 1)
            want_r = m["nat"][0] / m["nat"][1]
            got_r = im["w"] / im["h"]
            ratio_ok = abs(got_r - want_r) <= 0.02
            in_panel = (im["w"] <= m["panel"]["w"] + 1 and im["h"] <= m["panel"]["h"] + 1)
            no_page_scroll = m["scrollH"] <= m["vh"] + 1
            close_ok = bool(m["closeIn"]) and m["closeIn"]["y"] >= -1
            cap_ok = bool(m["capIn"]) and m["capIn"]["bottom"] <= m["vh"] + 1
            good = in_view and ratio_ok and in_panel and no_page_scroll and close_ok and cap_ok
            print(f"{label}: 渲染框 {im['w']:.0f}x{im['h']:.0f} @({im['x']:.0f},{im['y']:.0f}) "
                  f"视口 {m['vw']}x{m['vh']}，比例 {got_r:.3f}（应 {want_r:.3f}），"
                  f"object-fit={m['fit']}")
            print(f"      {'✓ 整张图完整可见、按原比例、按钮与文件名都在屏幕内' if good else '✗'}"
                  f"{'' if in_view else '（有边越界）'}{'' if ratio_ok else '（比例不对）'}"
                  f"{'' if in_panel else '（超出面板）'}{'' if no_page_scroll else '（页面被撑出滚动条）'}"
                  f"{'' if close_ok else '（关闭按钮跑出屏幕）'}{'' if cap_ok else '（文件名跑出屏幕）'}")
            if not good:
                ok = False
            pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_fs_{size[0]}x{size[1]}.png")
            pg.keyboard.press("Escape")
            time.sleep(0.4)
            api("DELETE", f"/api/files/{fid}")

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