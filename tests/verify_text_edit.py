# -*- coding: utf-8 -*-
"""验证文本节点的完整交互（对齐用户这一轮反复确认下来的最终行为）。

  ① 全新空节点 → 「尝试:」列表
  ② 单击「自己编写内容」→ 进编辑（工具条出现，尝试列表收起）
  ③ 编辑态点**画布空白** → 退出编辑；**没有内容**时回到**引导块**（提示+图标），
     不退回「尝试:」列表
  ④ **有内容**的节点 → 大字只读内容视图（16px）
  ⑤ **双击引导块** → 出现「输入内容...」输入框，并把画布聚焦到该节点放大到 **200%**
  ⑥ 从没开动过的节点：双击第一次只选中，第二次才进编辑（用独立画布跑，避免被 ⑤ 的缩放污染）
  ⑦ 上传 .txt/.md 建出来的节点一进来就是编辑态（自带工具条）

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。画布最后统一删。
"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
N1 = ".react-flow__node[data-id='t1']"   # 有正文
N2 = ".react-flow__node[data-id='t2']"   # 上传来的（fromUpload）
N3 = ".react-flow__node[data-id='t3']"   # 空的
STATE = ("(s)=>{const n=document.querySelector(s);return{bar:!!n.querySelector('.edit-toolbar'),"
         "ta:!!n.querySelector('.edit-ta'),try:!!n.querySelector('.try-item'),"
         "hint:!!n.querySelector('.empty-hint')}}")
ZOOM = ("()=>{const m=new DOMMatrixReadOnly("
        "getComputedStyle(document.querySelector('.react-flow__viewport')).transform);"
        "return +m.a.toFixed(2)}")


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


def center(pg, sel):
    return pg.evaluate("(s)=>{const r=document.querySelector(s+' .canvas-node')"
                       ".getBoundingClientRect();"
                       "return{x:r.x+r.width/2,y:r.y+r.height*0.35}}", sel)


def try_btn(pg, sel):
    return pg.evaluate("(s)=>{const e=[...document.querySelectorAll(s+' .try-item')]"
                       ".find(x=>/自己编写内容/.test(x.innerText));"
                       "if(!e)return null;const r=e.getBoundingClientRect();"
                       "return{x:r.x+r.width/2,y:r.y+r.height/2}}", sel)


def main():
    ok = True
    cid = api("POST", "/api/canvases", {"name": "文本节点交互（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {"nodes": [
        {"id": "t1", "type": "text", "position": {"x": 380, "y": 160},
         "data": {"title": "有正文", "content": "这里已经有一段正文了", "fileId": None,
                  "meta": {}, "width": 420, "height": 300}},
        {"id": "t2", "type": "text", "position": {"x": 980, "y": 160},
         "data": {"title": "上传来的.txt", "content": "这是上传的文本内容", "fileId": None,
                  "meta": {"fromUpload": True}, "width": 420, "height": 300}},
        {"id": "t3", "type": "text", "position": {"x": 420, "y": 580},
         "data": {"title": "空的文本节点", "content": "", "fileId": None,
                  "meta": {}, "width": 420, "height": 330}},
    ], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
        errs = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(N3, timeout=25000)
        time.sleep(1.8)

        # ⑦ 上传来的节点一进来就在编辑态
        up = pg.evaluate(STATE, N2)
        print(f"⑦ 上传 .txt 的节点自带编辑工具条: {'✓ 一进来就能写' if up['bar'] else '✗'}")
        ok = ok and up["bar"]

        # ① 全新空节点 → 尝试列表
        s = pg.evaluate(STATE, N3)
        print(f"① 全新空节点 → {'尝试列表' if s['try'] else '不是尝试列表'} "
              f"{'✓' if s['try'] else '✗'}")
        ok = ok and s["try"]

        # ② 单击「自己编写内容」
        b = try_btn(pg, N3)
        if not b:
            print("✗ 找不到「自己编写内容」按钮")
            ok = False
        else:
            pg.mouse.click(b["x"], b["y"])
            time.sleep(0.9)
            s = pg.evaluate(STATE, N3)
            good = s["bar"] and not s["try"]
            print(f"② 单击「自己编写内容」: {s} {'✓ 进编辑' if good else '✗'}")
            ok = ok and good

            # ③ 点空白 → 退出编辑，空内容回引导块
            pg.mouse.click(240, 860)
            time.sleep(1.0)
            s = pg.evaluate(STATE, N3)
            back = (not s["bar"]) and (not s["ta"]) and (not s["try"]) and s["hint"]
            print(f"③ 点空白 → {s} {'✓ 回到引导块' if back else '✗'}")
            ok = ok and back

            # ⑤ 双击引导块 → 输入框 + 聚焦 200%
            z0 = pg.evaluate(ZOOM)
            c = center(pg, N3)
            pg.mouse.dblclick(c["x"], c["y"])
            time.sleep(1.5)
            s = pg.evaluate(STATE, N3)
            z1 = pg.evaluate(ZOOM)
            good = s["ta"] and abs(z1 - 2) < 0.05
            print(f"⑤ 双击引导块: ta={s['ta']} 缩放 {z0}→{z1} "
                  f"{'✓ 输入框 + 放大到 200%' if good else '✗'}")
            ok = ok and good

        # ④ 有内容的节点 → 大字内容视图
        c1 = center(pg, N1)
        pg.mouse.click(c1["x"], c1["y"])
        time.sleep(0.9)
        s = pg.evaluate(STATE, N1)
        body = pg.evaluate("(s)=>{const d=document.querySelector(s+' .node-body > div');"
                           "return d?{fs:getComputedStyle(d).fontSize,"
                           "txt:(d.innerText||'').trim().slice(0,4)}:null}", N1)
        good = (not s["ta"]) and bool(body) and bool(body["txt"])
        print(f"④ 有内容节点 → 大字内容视图 {body} {'✓' if good else '✗'}")
        ok = ok and good


        # ⑥ 从没开动过的节点：双击第一次只选中，第二次才进编辑。
        #    用**一张全新画布**跑，避免被上面 ⑤ 的 200% 缩放污染。
        cid6 = api("POST", "/api/canvases", {"name": "双击门槛（可删）"})["id"]
        api("PUT", f"/api/canvases/{cid6}/graph", {"nodes": [
            {"id": "t1", "type": "text", "position": {"x": 400, "y": 200},
             "data": {"title": "有正文", "content": "这里已经有一段正文了", "fileId": None,
                      "meta": {}, "width": 420, "height": 300}},
        ], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
            "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
        pg.goto(f"{BASE}/#/c/{cid6}")
        pg.wait_for_selector(N1, timeout=25000)
        time.sleep(1.8)
        c6 = center(pg, N1)
        pg.mouse.dblclick(c6["x"], c6["y"])
        time.sleep(0.9)
        first = pg.evaluate(STATE, N1)["bar"]
        pg.mouse.dblclick(c6["x"], c6["y"])
        time.sleep(0.9)
        second = pg.evaluate(STATE, N1)["bar"]
        good = (not first) and second
        print(f"⑥ 没开动过的节点: 第一次双击={first}(应 False) 第二次={second}(应 True) "
              f"{'✓' if good else '✗'}")
        ok = ok and good
        api("DELETE", f"/api/canvases/{cid6}")

        app = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app else f"✗ 控制台报错: {app[:2]}")
        ok = ok and not app
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_text_edit.png")
        browser.close()

    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
