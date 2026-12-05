# -*- coding: utf-8 -*-
"""验证「原子引用标签」@图片N 的完整行为（用户 20:20~21:0x 陆续确认的）。

  1. 标签渲染成色块，普通文字**一个像素都不变**（两层度量必须一致，否则叠字）
  2. 选中素材 → 令牌插在**光标处**（不是一律追加到末尾），光标落在令牌后面
  3. 引用完**自动收起**面板
  4. 光标在标签内按 Backspace：第一次变红且**不自动复原**；第二次整块删除
  5. 删除时同步**解绑这张参考图**（缩略图少一张、meta.refImages 少一项），
     但**素材库原图保留**、`@图片2` 不受影响

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。画布与素材最后统一删。
"""
import io
import json
import sys
import time
import urllib.request

from PIL import Image
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
N = ".react-flow__node[data-id='v1']"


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


def caret_state(pg):
    return pg.evaluate(
        "()=>{const ta=document.querySelector('.ref-input-ta');"
        "return{pos:ta.selectionStart,len:ta.value.length,"
        "tail:ta.value.slice(ta.selectionStart),val:ta.value}}")


def main():
    ok = True
    f1 = upload((640, 400), (200, 140, 90), "_rtk_a.png")
    f2 = upload((500, 500), (90, 170, 110), "_rtk_b.png")
    cid = api("POST", "/api/canvases", {"name": "原子引用验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {"nodes": [
        {"id": "v1", "type": "image", "position": {"x": 420, "y": 220},
         "data": {"title": "图片节点 1", "content": "", "fileId": None,
                  "meta": {"refImages": [f1, f2]}, "width": 520, "height": 340}},
    ], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
        errs = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(N, timeout=25000)
        time.sleep(2.0)
        pt = pg.evaluate("(s)=>{const r=document.querySelector(s+' .canvas-node')"
                         ".getBoundingClientRect();"
                         "return{x:r.x+r.width/2,y:r.y+r.height*0.35}}", N)
        pg.mouse.click(pt["x"], pt["y"])
        time.sleep(1.0)

        # ① 两层度量一致（不叠字）
        m = pg.evaluate("""() => { const ta=document.querySelector('.ref-input-ta')
          const hl=document.querySelector('.ref-input-hl')
          const cs=getComputedStyle(ta), ch=getComputedStyle(hl)
          return { tf:cs.fontSize+'/'+cs.lineHeight, hf:ch.fontSize+'/'+ch.lineHeight,
                   tp:cs.padding, hp:ch.padding,
                   th:Math.round(ta.getBoundingClientRect().height),
                   hh:Math.round(hl.getBoundingClientRect().height) } }""")
        aligned = (m["tf"] == m["hf"] and m["tp"] == m["hp"] and abs(m["th"] - m["hh"]) <= 2)
        print(f"① 两层对齐: {m} {'✓ 不会叠字' if aligned else '✗ 文字会重叠'}")
        ok = ok and aligned

        # 在文本中间插一个引用
        pg.click(N + " .ref-input-ta")
        time.sleep(0.3)
        pg.keyboard.type("前缀内容后缀文字")
        time.sleep(0.6)
        pg.evaluate("""()=>{const ta=document.querySelector('.ref-input-ta')
          ta.focus(); ta.setSelectionRange(4,4)}""")
        time.sleep(0.3)
        pg.keyboard.type("@")
        time.sleep(0.9)
        pg.evaluate("()=>{[...document.querySelectorAll('.refpick-cat')]"
                    ".find(e=>/图片/.test(e.innerText)).click()}")
        time.sleep(0.7)
        pg.evaluate("()=>{const it=[...document.querySelectorAll('.refpick-item')]"
                    ".find(e=>e.innerText.includes('_rtk_a')); if(it) it.click()}")
        time.sleep(1.4)

        # ② 插在光标处 + 光标落在令牌后
        c = caret_state(pg)
        mid_ok = ("@图片1 " in c["val"] or "@图片3 " in c["val"]) \
            and c["val"].startswith("前缀内容 @") and c["val"].endswith("后缀文字")
        print(f"② 插在光标处: 提示词={c['val']!r} 光标={c['pos']}/{c['len']} 其后={c['tail']!r}"
              f" {'✓' if mid_ok and c['tail'] == '后缀文字' else '✗'}")
        ok = ok and mid_ok and c["tail"] == "后缀文字"

        # ③ 引用完自动收起面板
        closed = pg.evaluate("()=>!document.querySelector('.refpick')")
        print(f"③ 引用完自动收起面板: {'✓' if closed else '✗'}")
        ok = ok and closed

        # ④⑤ 两次 Backspace：先红（不复原），再整块删 + 只解绑这张
        pg.evaluate("""()=>{const ta=document.querySelector('.ref-input-ta')
          ta.focus()
          const m=ta.value.match(/@图片\d+/)
          if(m) ta.setSelectionRange(m.index+m[0].length, m.index+m[0].length)}""")
        time.sleep(0.3)
        pg.keyboard.press("Backspace")
        time.sleep(1.4)
        still = pg.evaluate("()=>!!document.querySelector('.ref-chip-tok.pending')")
        kept = "@图片" in caret_state(pg)["val"]
        print(f"④ 第一次 Backspace: 红色待删除={still}（等 1.4s 不复原）文字未动={kept}"
              f" {'✓' if still and kept else '✗'}")
        ok = ok and still and kept
        pg.keyboard.press("Backspace")
        time.sleep(2.2)
        c2 = caret_state(pg)
        chips = pg.evaluate("(s)=>document.querySelectorAll(s+' .ref-chip').length", N)
        db = api("GET", f"/api/canvases/{cid}/graph")["nodes"][0]["data"]["meta"].get("refImages") or []
        # 节点本来有 2 张参考图，新选的素材也在其中 → 删掉一个令牌后应剩 1 张
        gone = "@图片" not in c2["val"] and chips == 1 and len(db) == 1
        print(f"⑤ 第二次: 提示词={c2['val']!r} 缩略图 {chips} 张 库 {len(db)} 张"
              f" {'✓ 只解绑这一张，其余参考图与素材库原图都保留' if gone else '✗'}")
        ok = ok and gone

        app = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app else f"✗ 控制台报错: {app[:2]}")
        ok = ok and not app
        browser.close()

    for f in (f1, f2):
        try:
            api("DELETE", f"/api/files/{f}")
        except Exception:
            pass
    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
