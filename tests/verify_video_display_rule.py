# -*- coding: utf-8 -*-
"""验证视频节点的显示规则（用户 21:35 前后确认的两条）：

  1. **顶部功能条只有「有视频」的视频节点才显示**
     空节点那一排「首帧控制/多角度/打光/高清/元素编辑/图层分离」是给已有视频
     做后处理的入口，空节点显示它没有意义 —— 空节点该看到的是输入框。
  2. **底栏模型胶囊要显示模型名文字**（`Seedance 2.0 Fast` / `Seedream 5.0 Lite`）
     —— 用户一度要求去掉文字，后来又要求「恢复模型文字」，别再删。
  3. 有视频时**选中即显示** composer（2026-01-17 改：原先靠标题栏那颗
     「生成视频」按钮打开，按钮已按用户要求删除）

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。画布最后删掉。
"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    rq = urllib.request.Request(BASE + path, data=data,
                               headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(rq, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def main():
    ok = True
    vid = [f for f in api("GET", "/api/files")["files"] if f["kind"] == "video"]
    if not vid:
        print("素材库里没有视频，跳过")
        return 0
    cid = api("POST", "/api/canvases", {"name": "视频节点显示规则验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {"nodes": [
        {"id": "empty", "type": "video", "position": {"x": 200, "y": 160},
         "data": {"title": "空视频节点", "content": "", "fileId": None,
                  "meta": {}, "width": 460, "height": 300}},
        {"id": "full", "type": "video", "position": {"x": 800, "y": 160},
         "data": {"title": "有视频节点", "content": "", "fileId": vid[0]["id"],
                  "meta": {}, "width": 460, "height": 300}},
    ], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 850})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".react-flow__node[data-id='full']", timeout=25000)
        time.sleep(2.4)

        def click_node(nid):
            b = pg.evaluate("""(n)=>{const e=document.querySelector(
                `.react-flow__node[data-id='${n}'] .canvas-node`);
                const r=e.getBoundingClientRect();
                return {x:r.x+r.width/2, y:r.y+r.height*0.5}}""", nid)
            pg.mouse.click(b["x"], b["y"])
            time.sleep(1.4)

        def bar(nid):
            sel = ".react-flow__node[data-id='%s'] .img-toolbar" % nid
            return pg.evaluate("(s)=>!!document.querySelector(s)", sel)

        def composer(nid):
            sel = ".react-flow__node[data-id='%s'] .node-composer" % nid
            return pg.evaluate("(s)=>!!document.querySelector(s)", sel)

        def pills(nid):
            sel = ".react-flow__node[data-id='%s'] .composer-foot .composer-pill" % nid
            return pg.evaluate("(s)=>[...document.querySelectorAll(s)].map(e=>e.textContent.trim())", sel)

        # ① 空节点：无功能条、有输入框
        click_node("empty")
        g1 = bar("empty") is False
        g1b = composer("empty") is True
        print(f"① 选中空视频节点 → 功能条={bar('empty')} 输入框={composer('empty')}",
              "✓ 无功能条、有输入框" if (g1 and g1b) else "✗")
        ok = ok and g1 and g1b

        # ② 有视频节点：有功能条、**选中不显示 composer**
        click_node("full")
        g2 = bar("full") is True
        # ⚠️ 规则又变回来了（源码 nodes.tsx 的 VideoNode 里注释标了「已澄清两次」）：
        #     「存在数据的视频节点就不需要出现下方的对话框」。
        #     空节点（!fileId）才「选中即显示」—— 那是新节点唯一的输入入口；
        #     有视频时点**视频右上角的魔杖**（openGen）临时叫出输入框。
        #     本脚本早期版本写的是「选中即显示」（以为标题栏那颗按钮被删了就没入口），
        #     但魔杖入口补上后就不该再指望选中即显示 —— 那条判据已与产品行为相反。
        g2b = composer("full") is False
        print(f"② 选中有视频节点 → 功能条={bar('full')} 输入框={composer('full')}",
              "✓ 有功能条、选中不显示输入框（走魔杖入口）" if (g2 and g2b) else "✗")
        ok = ok and g2 and g2b

        # ③ 点魔杖叫出 composer → 模型名文字要显示
        wand = pg.evaluate("""()=>{const e=document.querySelector(
            ".react-flow__node[data-id='full'] .node-media button");
          if(!e)return null;const r=e.getBoundingClientRect();
          return {x:r.x+r.width/2, y:r.y+r.height/2}}""")
        if wand:
            pg.mouse.click(wand["x"], wand["y"])
            time.sleep(1.3)
        pl = pills("full")
        g3 = any("Seedance" in t for t in pl)
        print(f"③ 点魔杖叫出输入框 → 底栏胶囊={pl}",
              "✓ 模型名文字在" if g3 else "✗ 模型名文字丢了（用户要求恢复）")
        ok = ok and g3

        print("✓ 控制台无报错" if not errs else f"✗ 控制台报错: {errs[:2]}")
        ok = ok and not errs
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_vid_display_rule.png")
        browser.close()

    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
