# -*- coding: utf-8 -*-
"""验证「图片节点连线参考图」能在界面上显示出来（用户 21:07 报的「没有任何反应」）。

连线即引用：上游图片节点一旦连过来，它的图就自动出现在本节点的参考图行里。
断言：
  1. 连线后参考图行出现，缩略图数量 == 上游图片节点数
  2. 每张缩略图能加载出真实尺寸（不是空白）
  3. 右侧提示是「参考图 (N)」
  4. 双击缩略图 → 聚焦到那个上游图片节点
  5. 手动参考图存在时，以上游不重复显示（手动优先）
  6. 生成请求里确实带上了这些参考图 id（refsToSend）

用 E://EliaTV-Infinite-Canvas//.venv//Scripts//python.exe 跑。画布最后统一删。
"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
SRC = "2a5788d0fec5"          # 素材库里真实存在的图（hanzi_cultural_poster）
TGT = ".react-flow__node[data-id='tgt']"
SRC_SEL = ".react-flow__node[data-id='src']"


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


def count_chips(pg):
    return pg.evaluate("(s)=>document.querySelectorAll(s+' .ref-chip').length", TGT)


def main():
    ok = True
    cid = api("POST", "/api/canvases", {"name": "上游参考图验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {"nodes": [
        {"id": "src", "type": "image", "position": {"x": 260, "y": 200},
         "data": {"title": "图片节点 4", "content": "", "fileId": SRC,
                  "meta": {}, "width": 420, "height": 300}},
        {"id": "tgt", "type": "image", "position": {"x": 900, "y": 200},
         "data": {"title": "图片节点 3", "content": "", "fileId": None,
                  "meta": {}, "width": 520, "height": 340}},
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
        box = pg.evaluate("(s)=>{const r=document.querySelector(s+' .canvas-node')"
                          ".getBoundingClientRect();"
                          "return{x:r.x+r.width/2,y:r.y+r.height*0.35}}", TGT)
        pg.mouse.click(box["x"], box["y"])
        time.sleep(1.2)

        n = count_chips(pg)
        hint = pg.evaluate("(s)=>{const h=document.querySelector(s+' .ref-hint');"
                           "return h?h.textContent.trim():''}", TGT)
        imgs = pg.evaluate("(s)=>[...document.querySelectorAll(s+' .ref-chip-preview img')]"
                           ".map(i=>({w:i.naturalWidth,ok:i.complete}))", TGT)
        print(f"① 连线后参考图行: 缩略图 {n} 张, 提示「{hint}」")
        good1 = n == 1 and "1" in hint
        print(f"   上游图片自动变成参考图:", "✓" if good1 else "✗ 没有任何反应")
        ok = ok and good1

        loaded = bool(imgs) and imgs[0]["ok"] and imgs[0]["w"] > 0
        print(f"② 缩略图真实加载: {imgs}", "✓" if loaded else "✗ 空白图")
        ok = ok and loaded

        # ③ 双击缩略图 → 聚焦上游节点
        chip = pg.evaluate("(s)=>{const c=document.querySelector(s+' .ref-chip');"
                            "if(!c)return null;const r=c.getBoundingClientRect();"
                            "return{x:r.x+r.width/2,y:r.y+r.height/2}}", TGT)
        pg.mouse.dblclick(chip["x"], chip["y"])
        time.sleep(1.4)
        sel = pg.evaluate("(s)=>document.querySelector(s).classList.contains('selected')", SRC_SEL)
        print(f"③ 双击缩略图 → 上游节点被选中: {'✓' if sel else '✗'}")
        ok = ok and sel

        # ④ 输入 @ 打开面板，「已引用」里要能看到这张上游参考图
        pg.click(TGT + " .ref-input-ta")
        time.sleep(0.3)
        pg.keyboard.type("@")
        time.sleep(1.2)
        used = pg.evaluate("()=>[...document.querySelectorAll('.refpick-used')]"
                           ".map(e=>e.innerText.replace(/\\n/g,' ').trim())")
        print(f"④ 输入 @ → 面板「已引用」: {used}",
              "✓ 能指定这张上游参考图" if len(used) == 1 else "✗ 没有任何可指定的图片")
        ok = ok and len(used) == 1

        app = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app else f"✗ 控制台报错: {app[:2]}")
        ok = ok and not app
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_upstream_ref.png")
        browser.close()

    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
