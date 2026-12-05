# -*- coding: utf-8 -*-
"""验证图片/视频节点的媒体区**四角都是圆角**（用户报「上方是直角边框」）。

根因：.node-media 只写了 `border-radius: 0 0 9px 9px`（只圆下面两角），
注释里的假设是「上边缘被 .node-header 盖住」。但 .node-header 现在**全项目
已经没有任何地方在用**（标题是 .node-title，绝对定位浮在卡片上方、不占高），
媒体区就是卡片的第一个内容块、直接顶到卡片上边缘 → 上面两角露出图片的直角。

断言两层：
  1) DOM：.node-media 的四个角 border-radius 都 > 0
  2) 像素：上传一张纯色图，截图量卡片四个角 —— 角上**不该**是图片的颜色，
     只有卡片中心才该是图片颜色（圆心在角外 → 被圆角裁掉）
第 2 层是关键：只查 CSS 属性的话，写错了但被别的规则覆盖时测不出来。

⚠️ 本脚本会生成/删除自己的测试图（tests/_corner_red.png）。
用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。
"""
import json
import sys
import time
import urllib.request

from PIL import Image
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
FIXTURE = "E:/EliaTV-Infinite-Canvas/tests/_corner_red.png"
RED = (214, 45, 45)


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def make_fixture():
    Image.new("RGB", (1200, 800), RED).save(FIXTURE)


def is_red(px, tol=48):
    r, g, b = px[0], px[1], px[2]
    return r > 140 and (r - g) > tol and (r - b) > tol


MEDIA = """() => {
  const el = document.querySelector('.react-flow__node[data-id="img1"] .node-media')
  if (!el) return null
  const cs = getComputedStyle(el)
  return { tl: cs.borderTopLeftRadius, tr: cs.borderTopRightRadius,
           bl: cs.borderBottomLeftRadius, br: cs.borderBottomRightRadius,
           overflow: cs.overflow }
}"""


def main():
    make_fixture()
    cid = api("POST", "/api/canvases", {"name": "圆角验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {
        "nodes": [{"id": "img1", "type": "image", "position": {"x": 240, "y": 150},
                   "data": {"title": "img1", "content": "", "fileId": None, "meta": {},
                            "width": None, "height": None}}],
        "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
    print(f"测试画布: {cid}")
    ok = True
    shot = "E:/EliaTV-Infinite-Canvas/tests/_corner_shot.png"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
        errs: list[str] = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".react-flow__node[data-id='img1']", timeout=20000)
        time.sleep(1.1)
        pg.set_input_files(".react-flow__node[data-id='img1'] input[type=file]", FIXTURE)
        time.sleep(2.0)

        # ── 用例 1：四个角的 border-radius 都 > 0 ─────────────────────
        m = pg.evaluate(MEDIA)
        vals = {k: float(str(m[k]).replace("px", "")) for k in ("tl", "tr", "bl", "br")} if m else {}
        print(f"用例1 .node-media 四角圆角: TL={m and m['tl']} TR={m and m['tr']} "
              f"BL={m and m['bl']} BR={m and m['br']}  overflow={m and m['overflow']}")
        if not (m and all(v > 0 for v in vals.values())):
            print("      ✗ 有角是直角")
            ok = False
        else:
            print("      ✓ 四角都是圆角")

        # ── 用例 2：像素级 —— 角上不能是图片颜色，中心必须是 ───────────
        rect = pg.evaluate("""() => { const r =
          document.querySelector('.react-flow__node[data-id="img1"] .canvas-node').getBoundingClientRect()
          return { x: r.x, y: r.y, w: r.width, h: r.height } }""")
        clip = {"x": round(rect["x"]), "y": round(rect["y"]),
                "width": round(rect["w"]), "height": round(rect["h"])}
        pg.screenshot(path=shot, clip=clip)
        im = Image.open(shot).convert("RGB")
        w, h = im.size
        pts = {
            "左上": (3, 3), "右上": (w - 4, 3),
            "左下": (3, h - 4), "右下": (w - 4, h - 4),
            "中心": (w // 2, h // 2),
        }
        got = {k: im.getpixel(v) for k, v in pts.items()}
        corners_clean = all(not is_red(got[k]) for k in ("左上", "右上", "左下", "右下"))
        center_is_img = is_red(got["中心"])
        print(f"用例2 像素采样（卡片 {w}x{h}，纯色图 {RED}）:")
        for k in pts:
            print(f"      {k}: {got[k]} {'← 图片色' if is_red(got[k]) else '← 卡片底色/背景'}")
        print(f"      四角都不是图片色: {'✓' if corners_clean else '✗ 有直角露出来了'}；"
              f"中心是图片色: {'✓' if center_is_img else '✗ 图片没铺满'}")
        if not (corners_clean and center_is_img):
            ok = False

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
