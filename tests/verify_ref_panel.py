# -*- coding: utf-8 -*-
"""验证 LibTV「全能参考」面板的两个交互 bug 修复（用户 18:46 报的）。

  1. 输入框里打 `@` → 面板自动弹出；从素材里选一张后，提示词应该是
     `一个 @图片1`，**不能**是 `@@图片1`（用户是打着 @ 打开面板的，
     结尾那个 @ 要被令牌替换掉，而不是再拼一个）。
  2. 面板要**跟着画布缩放/平移**走：画布缩放不触发 window 的 scroll 事件，
     以前弹层会留在原地、和锚点（节点里的 composer）对不上。
     锚点被缩出屏幕时，面板要贴边留在视口内。

用 E://EliaTV-Infinite-Canvas//.venv//Scripts//python.exe 跑。画布最后统一删。
"""
import io
import json
import sys
import time
import urllib.request

from PIL import Image
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
V = ".react-flow__node[data-id='v1']"
PROMPT = "(s)=>{const t=document.querySelector(s+' .node-composer textarea'); return t?t.value:''}"
GEO = ("()=>{const p=document.querySelector('.refpick').getBoundingClientRect();"
       "const c=document.querySelector('.react-flow__node[data-id=\"v1\"] .node-composer')"
       ".getBoundingClientRect();"
       "return {pl:Math.round(p.left), cl:Math.round(c.left), inView: c.left>0}}")


def api(method: str, path: str, body=None, tries=3):
    data = json.dumps(body).encode() if body is not None else None
    for i in range(tries):
        try:
            req = urllib.request.Request(
                BASE + path, data=data,
                headers={"Content-Type": "application/json"}, method=method)
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read() or b"{}")
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(0.5)


def upload(size, color, name):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    bnd = "----wb"
    body = (f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; "
            f"filename=\"{name}\"\r\nContent-Type: image/png\r\n\r\n").encode() \
        + buf.getvalue() \
        + f"\r\n--{bnd}\r\nContent-Disposition: form-data; name=\"kind\"\r\n\r\nimage\r\n--{bnd}--\r\n".encode()
    rq = urllib.request.Request(f"{BASE}/api/files", data=body,
                                headers={"Content-Type": f"multipart/form-data; boundary={bnd}"})
    with urllib.request.urlopen(rq) as r:
        return json.loads(r.read())["id"]


def main():
    ok = True
    fid = upload((640, 400), (200, 140, 90), "_at_wide.png")
    cid = api("POST", "/api/canvases", {"name": "参考面板验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {"nodes": [
        {"id": "v1", "type": "video", "position": {"x": 760, "y": 300},
         "data": {"title": "视频节点 1", "content": "", "fileId": None,
                  "meta": {}, "width": 460, "height": 300}},
    ], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1600, "height": 950})
        errs = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(V, timeout=25000)
        time.sleep(1.8)
        pt = pg.evaluate("(s)=>{const r=document.querySelector(s+' .canvas-node')"
                         ".getBoundingClientRect();"
                         "return{x:r.x+r.width/2,y:r.y+r.height*0.3}}", V)
        pg.mouse.click(pt["x"], pt["y"])
        time.sleep(0.9)

        # ① 打 @ → 面板弹出
        pg.click(V + " .node-composer textarea")
        time.sleep(0.3)
        pg.keyboard.type("一个")
        pg.keyboard.type("@")
        time.sleep(1.0)
        opened = pg.evaluate("()=>!!document.querySelector('.refpick')")
        print(f"用例1 输入 @ 自动弹出面板: {'✓' if opened else '✗'}")
        ok = ok and opened

        # ② 面板跟随画布缩放
        for label, dy in (("放大×2", -200), ("缩小×2", 200)):
            pg.mouse.move(800, 600)
            for _ in range(2):
                pg.mouse.wheel(0, dy)
                time.sleep(0.2)
            time.sleep(1.0)
            g = pg.evaluate(GEO)
            good = (g["inView"] and abs(g["pl"] - g["cl"]) <= 40) \
                or (not g["inView"] and g["pl"] == 8)
            print(f"      画布{label}后 面板 left={g['pl']} / composer left={g['cl']}"
                  f"（锚点在屏内={g['inView']}）{'✓ 跟住了' if good else '✗ 留在原地'}")
            ok = ok and good

        # ③ 选素材 → 提示词不能出现 @@
        pg.evaluate("()=>{[...document.querySelectorAll('.refpick-cat')]"
                    ".find(e=>/图片/.test(e.innerText)).click()}")
        time.sleep(0.7)
        pg.evaluate("()=>{const it=[...document.querySelectorAll('.refpick-item')]"
                    ".find(e=>/_at_wide/.test(e.innerText)); if(it) it.click()}")
        time.sleep(1.1)
        tok = pg.evaluate(PROMPT, V)
        good2 = "@@" not in tok and "@图片1" in tok
        print(f"用例2 选素材后提示词 = {tok!r}  {'✓ 没有 @@图片1' if good2 else '✗'}")
        ok = ok and good2

        app = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app else f"✗ 控制台报错: {app[:2]}")
        ok = ok and not app
        browser.close()

    try:
        api("DELETE", f"/api/files/{fid}")
    except Exception:
        pass
    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
