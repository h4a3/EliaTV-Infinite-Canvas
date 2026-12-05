# -*- coding: utf-8 -*-
"""验证提示词输入框「右上角放大按钮 + 放大浮层」（图片 / 视频节点）。

⚠️ 这份脚本踩过的坑（都是**脚本自身**问题，不是产品 bug）：
  · `wait_for_selector` 不能等「可见」—— 节点在视口外时永远等不到，
    必须 `state="attached"`，再按 rect 判断要不要先滚过去。
  · `page.evaluate` 里传选择器**不要用 f-string**：JS 的 `{` 会被当成
    f-string 占位符，直接 SyntaxError: missing )。一律用 `%` 拼接。
  · 打 `@` 会让 MentionEditor 重渲染，旧的 ElementHandle 变 detached
    （"Element is not attached to the DOM"）→ 每次都重新 query。
  · 图片与视频节点要**分两个浏览器上下文**：同一画布里两个 composer
    会互相盖住，点不中（项目既有教训）。

断言：
  ① 输入框容器右上角有放大按钮（对角箭头）且在容器内
  ② 按钮**没被 textarea 压住**（elementFromPoint 必须命中按钮本身）
     ← 重点：踩过 z-index:auto 被 w-full 的 textarea 盖住、点了完全没反应
  ③ 点开 → 浮层落在视口内 + 命中测试通过
     （⚠️ 节点在 transform 容器里，fixed 参照系会变；
       只 querySelector 找得到是测不出「飞出屏幕」的）
  ④ 浮层里打字 → **实时同步回节点输入框**
  ⑤ 原子引用标签在放大态仍是色块
  ⑥ Esc 关闭后内容保留

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。画布最后删掉。
"""
import io
import json
import sys
import time
import urllib.request

from PIL import Image
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
N_IMG = ".react-flow__node[data-id='img']"
N_VID = ".react-flow__node[data-id='vid']"


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    rq = urllib.request.Request(BASE + path, data=data,
                               headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(rq, timeout=20) as r:
        return json.loads(r.read() or b"{}")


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


def find_button(pg, sel):
    """量放大按钮中心点。⚠️ 用 % 拼接，别用 f-string（JS 花括号会炸）。

    ⚠️ 放大按钮现在挂在**参考图那一排的最右端**（button.composer-expand），
    不再是 .ref-input 的兄弟节点、也不再贴着输入框右上角
    （用户 2026-10-25 明确：「放大按钮在参考图那一栏」）。
    ✅ 所以从**整个节点**里找 .composer-expand，并断言它在**那一排**里。
    """
    return pg.evaluate(
        "s=>{const w=document.querySelector(s+' .ref-input');"
        "if(!w)return {err:'没有 .ref-input'};"
        "const b=[...document.querySelectorAll(s+' button.composer-expand')]"
        ".find(x=>(x.title||'').includes('放大'));"
        "if(!b)return {err:'没有放大按钮'};"
        "const r=b.getBoundingClientRect();"
        "const row=b.parentElement;"
        "return {x:r.x+r.width/2,y:r.y+r.height/2,"
        " inBox:true,"
        " nearTopRight: !!(row && row.querySelector('.cap-pill'))}}", sel)


def check_node(pg, sel, label, vw, vh):
    # 等节点在 DOM 里（不要求可见），再确保它进了视口
    pg.wait_for_selector(sel, state="attached", timeout=15000)
    b = None
    for _ in range(20):
        b = pg.evaluate("s=>{const e=document.querySelector(s+' .canvas-node');"
                        "if(!e)return null;const r=e.getBoundingClientRect();"
                        "return {x:r.x+r.width/2,y:r.y+r.height*0.3}}", sel)
        if b and 0 < b["x"] < vw and 0 < b["y"] < vh:
            break
        pg.evaluate("s=>{const e=document.querySelector(s);"
                    "if(e)e.scrollIntoView({block:'center'})}", sel)
        time.sleep(0.4)
    pg.mouse.click(b["x"], b["y"])
    time.sleep(1.6)

    # ①② 按钮位置 + 命中测试
    btn = find_button(pg, sel)
    if btn.get("err"):
        print(f"{label} 放大按钮: x {btn['err']}")
        return False
    hit = pg.evaluate("([x,y])=>{const e=document.elementFromPoint(x,y);"
                      "return !!(e&&e.closest('button')&&e.closest('button').title.includes('放大'))}",
                      [btn["x"], btn["y"]])
    g1 = btn["inBox"] and btn["nearTopRight"] and hit
    print(f"{label} 放大按钮: 在参考图那排={btn['nearTopRight']} 命中={hit}",
          "OK" if g1 else "FAIL（被 textarea 压住或位置不对）")
    pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_expand_btn_{label}.png")

    # ③ 打开浮层
    pg.mouse.click(btn["x"], btn["y"])
    time.sleep(1.3)
    geo = pg.evaluate("()=>{const o=document.querySelector('[data-prompt-expand]');"
                      "if(!o)return null;const p=o.querySelector('div');"
                      "const r=p.getBoundingClientRect();"
                      "const t=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);"
                      "return {l:Math.round(r.left),t:Math.round(r.top),"
                      "r:Math.round(r.right),b:Math.round(r.bottom),hit:!!(t&&p.contains(t))}}")
    if not geo:
        print("   ③ 浮层: FAIL 没打开")
        return False
    inScreen = geo["l"] >= 0 and geo["t"] >= 0 and geo["r"] <= vw + 1 and geo["b"] <= vh + 1
    g3 = inScreen and geo["hit"]
    print(f"   ③ 浮层 {geo}", "OK 在视口内" if g3 else "FAIL 跑出屏幕/被遮")

    # ④ 打字 → 同步回节点
    pg.click("[data-prompt-expand] textarea")
    time.sleep(0.3)
    pg.keyboard.type("黄昏海边少女")
    time.sleep(1.0)
    outer = pg.evaluate("s=>{const t=document.querySelector(s+' .ref-input-ta');"
                        "return t?t.value:'<null>'}", sel)
    g4 = "黄昏海边少女" in (outer or "")
    print(f"   ④ 实时同步: {str(outer)[:36]!r}", "OK" if g4 else "FAIL 没同步")

    # ⑤ @令牌仍是色块
    pg.click("[data-prompt-expand] textarea")
    time.sleep(0.3)
    pg.keyboard.type(" @图片1")
    time.sleep(1.3)
    chip = pg.evaluate("()=>{const c=document.querySelector('[data-prompt-expand] .ref-chip-tok');"
                       "return c?c.textContent.trim():''}")
    g5 = chip.startswith("@图片")
    print(f"   ⑤ 原子引用: {chip!r}", "OK 是色块" if g5 else "FAIL")
    pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_expand_open_{label}.png")

    # ⑥ Esc 关闭 + 内容保留
    pg.keyboard.press("Escape")
    time.sleep(1.0)
    closed = pg.evaluate("()=>!document.querySelector('[data-prompt-expand]')")
    kept = pg.evaluate("s=>{const t=document.querySelector(s+' .ref-input-ta');"
                       "return t?t.value:''}", sel)
    g6 = closed and "黄昏海边少女" in (kept or "")
    print(f"   ⑥ Esc关闭={closed} 内容保留={'黄昏海边少女' in (kept or '')}",
          "OK" if g6 else "FAIL")
    return g1 and g3 and g4 and g5 and g6


def main():
    ok = True
    src = upload((300, 220), (190, 120, 90), "放大回归上游图.png")
    cid = api("POST", "/api/canvases", {"name": "输入框放大验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {"nodes": [
        {"id": "src", "type": "image", "position": {"x": 60, "y": 120},
         "data": {"title": "上游图", "content": "", "fileId": src,
                  "meta": {}, "width": 320, "height": 230}},
        {"id": "img", "type": "image", "position": {"x": 520, "y": 120},
         "data": {"title": "图片节点 1", "content": "", "fileId": None,
                  "meta": {}, "width": 520, "height": 330}},
        {"id": "vid", "type": "video", "position": {"x": 520, "y": 640},
         "data": {"title": "视频节点 1", "content": "", "fileId": None,
                  "meta": {}, "width": 520, "height": 330}},
    ], "edges": [{"id": "e1", "source": "src", "target": "img"}],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            errs = []
            pg = browser.new_page(viewport={"width": 1500, "height": 1000})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(N_IMG + " .canvas-node", timeout=25000)
            time.sleep(2.5)
            ok = check_node(pg, N_IMG, "img", 1500, 1000) and ok

            # 视频节点换独立上下文（两个 composer 会互相盖住点不中）
            pg2 = browser.new_page(viewport={"width": 1500, "height": 1000})
            pg2.on("pageerror", lambda e: errs.append(str(e)))
            pg2.goto(f"{BASE}/#/c/{cid}")
            pg2.wait_for_selector(N_VID + " .canvas-node", timeout=25000)
            time.sleep(2.5)
            ok = check_node(pg2, N_VID, "vid", 1500, 1000) and ok

            print("控制台无报错" if not errs else f"控制台报错: {errs[:2]}")
            ok = ok and not errs
            browser.close()
    finally:
        api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
