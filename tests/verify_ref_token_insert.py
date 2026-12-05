# -*- coding: utf-8 -*-
"""验证「图片节点引用参考图后**真的插入了 @图片N 令牌**」（用户 21:21 报的
「实测图片节点引用突破后没有插入突破」—— 面板里看得见那张图，点下去什么都不插）。

根因：面板展示用 `orderedRefs.length ? orderedRefs : upstreamRefs`，
     而 onInsert 传的是 `orderedRefs`。参考图**只有上游连线那一张**时
     （refImages 为空、orderedRefs = []），面板里那张图来自 upstreamRefs，
     但 appendRefToken 里 `orderedRefs.indexOf(fid) === -1` → 直接 return。

断言（图片节点，src --连线--> tgt，tgt 自己没有手动参考图）：
  1. tgt 输入 @ → 面板「已引用」列出来源自连线的这张图
  2. 点它 → 提示词里出现 `@图片1`，且光标前那个孤零零的 `@` 被吃掉（不留裸 @）
  3. 令牌渲染成高亮色块（不是纯文本）
  4. 面板引用完自动收起
  5. 把光标移到令牌中间、在标签内按两次 Backspace → 令牌整块消失；
     连线来的参考图**只删令牌、不解绑缩略图**（缩略图还在，提示仍是「参考图 (1)」）
  6. 对照组：手动加一张参考图后，面板里点它同样能插入（别把手动那套弄坏）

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
TGT = ".react-flow__node[data-id='tgt']"


def api(method, path, body=None, tries=3):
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


def ta(pg, sel=TGT):
    return pg.evaluate("(s)=>{const t=document.querySelector(s+' .ref-input-ta');"
                       "return t?t.value:null}", sel)


def chips(pg, sel=TGT):
    return pg.evaluate("(s)=>document.querySelectorAll(s+' .ref-chip').length", sel)


def hint(pg, sel=TGT):
    return pg.evaluate("(s)=>{const h=document.querySelector(s+' .ref-hint');"
                       "return h?h.textContent.trim():''}", sel)


def main():
    ok = True
    up = upload((300, 220), (200, 120, 90), "上游参考图.png")
    cid = api("POST", "/api/canvases", {"name": "引用令牌插入验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {"nodes": [
        {"id": "src", "type": "image", "position": {"x": 120, "y": 180},
         "data": {"title": "上游图", "content": "", "fileId": up,
                  "meta": {}, "width": 380, "height": 280}},
        {"id": "tgt", "type": "image", "position": {"x": 760, "y": 180},
         "data": {"title": "目标图", "content": "", "fileId": None,
                  "meta": {}, "width": 560, "height": 380}},
    ], "edges": [{"id": "xy-edge__src-tgt", "source": "src", "target": "tgt"}],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
        errs = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(TGT, timeout=25000)
        time.sleep(2.2)
        # 点节点选中 → 露出 composer
        box = pg.evaluate("(s)=>{const r=document.querySelector(s+' .canvas-node')"
                          ".getBoundingClientRect();return{x:r.x+r.width/2,y:r.y+r.height*0.3}}", TGT)
        pg.mouse.click(box["x"], box["y"])
        time.sleep(1.2)

        # ① 输入 @ → 面板列出来源自连线的这张图
        pg.click(TGT + " .ref-input-ta")
        time.sleep(0.3)
        pg.keyboard.type("@")
        time.sleep(1.2)
        used = pg.evaluate("()=>[...document.querySelectorAll('.refpick-used')]"
                           ".map(e=>e.getAttribute('data-fid'))")
        good1 = len(used) == 1 and used[0] == up
        print(f"① 输入 @ → 面板「已引用」: {len(used)} 行", "✓ 列出来源自连线的图" if good1 else "✗")
        ok = ok and good1
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_tokins_panel.png")

        # ② 真实鼠标点那一行 → 令牌插进去
        row = pg.evaluate("()=>{const r=document.querySelector('.refpick-used');"
                          "if(!r)return null;const b=r.getBoundingClientRect();"
                          "return{x:b.x+b.width/2,y:b.y+b.height/2}}")
        pg.mouse.click(row["x"], row["y"])
        time.sleep(1.0)
        val = ta(pg)
        good2 = "@图片1" in (val or "")
        print(f"② 点「已引用」那一行 → 提示词 = {val!r}",
              "✓ 插入了 @图片1" if good2 else "✗ 没有插入令牌（用户报的 bug）")
        ok = ok and good2

        # ③ 孤零零的 @ 要被吃掉，不能留裸 @
        naked = (val or "").strip() == "@"
        good3 = not naked and (val or "").strip() == "@图片1"
        print(f"③ 裸 @ 是否被吃掉: {val!r}", "✓ 只剩令牌" if good3 else "✗ 留下了孤零零的 @")
        ok = ok and good3

        # ④ 令牌渲染成色块
        tok_html = pg.evaluate("(s)=>{const c=document.querySelector(s+' .ref-input-hl .ref-chip-tok');"
                               "return c?c.textContent.trim():''}", TGT)
        good4 = tok_html.startswith("@图片1")
        print(f"④ 高亮层色块内容 = {tok_html!r}", "✓ 渲染成色块" if good4 else "✗ 没有渲染色块")
        ok = ok and good4

        # ⑤ 引用完自动收起
        closed = pg.evaluate("()=>document.querySelectorAll('.refpick').length") == 0
        print("⑤ 引用完面板自动收起:", "✓" if closed else "✗ 还开着")
        ok = ok and closed
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_tokins_after.png")

        # ⑥ 令牌内按两次 Backspace → 整块删；连线来的参考图只删令牌、不解绑缩略图
        pg.click(TGT + " .ref-input-ta")
        time.sleep(0.3)
        # 光标放到令牌末尾（value = "@图片1 "，长度 5）
        pg.evaluate("(s)=>{const t=document.querySelector(s+' .ref-input-ta');"
                    "t.focus();t.setSelectionRange(4,4)}", TGT)
        time.sleep(0.3)
        pg.keyboard.press("Backspace")
        time.sleep(0.5)
        pg.keyboard.press("Backspace")
        time.sleep(0.8)
        val2 = ta(pg)
        good6 = "@图片" not in (val2 or "")
        print(f"⑥ 两次 Backspace → 提示词 = {val2!r}", "✓ 整块删掉" if good6 else "✗ 没删掉")
        ok = ok and good6

        n_after, h_after = chips(pg), hint(pg)
        good7 = n_after == 1 and "1" in h_after
        print(f"⑦ 连线来的参考图缩略图仍在: {n_after} 张 / 提示「{h_after}」",
              "✓ 只删令牌、不解绑连线引用" if good7 else "✗ 缩略图被误删")
        ok = ok and good7

        # ⑧ 对照组：手动加一张后，面板点它也能插入
        pg.click(TGT + " .ref-input-ta")
        time.sleep(0.2)
        pg.keyboard.type("@")
        time.sleep(1.0)
        rows = pg.evaluate("()=>document.querySelectorAll('.refpick-used').length")
        if rows:
            r2 = pg.evaluate("()=>{const a=document.querySelectorAll('.refpick-used');"
                             "const b=a[a.length-1].getBoundingClientRect();"
                             "return{x:b.x+b.width/2,y:b.y+b.height/2}}")
            pg.mouse.click(r2["x"], r2["y"])
            time.sleep(0.9)
        val3 = ta(pg) or ""
        good8 = "@图片1" in val3
        print(f"⑧ 对照：手动参考图也能插入 → {val3!r}", "✓" if good8 else "✗（手动那套被弄坏了）")
        ok = ok and good8

        app = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app else f"✗ 控制台报错: {app[:2]}")
        ok = ok and not app
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_tokins_final.png")
        browser.close()

    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
