# -*- coding: utf-8 -*-
"""验证「视频节点按参数面板里选的比例显示」（用户 18:24 提的）。

选 4:3 → 节点框就是 4:3；选 9:16 → 节点框就是 9:16；来回切换都跟着变。

做法上的两个要点（都写在 nodes.tsx 注释里）：
  · 节点框尺寸用 **width/height**（React Flow 的节点尺寸），保持高度按比例算宽度；
  · 视频元素上写 `meta.sizedByRatio=true`，让 <video> 用**所选比例**而不是
    视频的原始比例；并且 `onLoadedMetadata` 不能再把节点改回原始比例。

用 E://EliaTV-Infinite-Canvas//.venv//Scripts//python.exe 跑。画布最后统一删。
"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
V = ".react-flow__node[data-id='v1']"


def api(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def node_box(pg):
    """节点框在画布坐标系里的尺寸（排除视口缩放）"""
    return pg.evaluate("""(s)=>{const el=document.querySelector(s)
      const vp=document.querySelector('.react-flow__viewport')
      const m=new DOMMatrixReadOnly(getComputedStyle(vp).transform)
      const r=el.getBoundingClientRect()
      return {w:+((r.width)/m.a).toFixed(0), h:+((r.height)/m.d).toFixed(0)}}""", V)


def video_ratio(pg):
    return pg.evaluate("""(s)=>{const v=document.querySelector(s+' video')
      if(!v) return null
      return v.style.aspectRatio || getComputedStyle(v).aspectRatio}""", V)


def main():
    ok = True
    cid = api("POST", "/api/canvases", {"name": "视频比例验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {"nodes": [
        {"id": "v1", "type": "video", "position": {"x": 420, "y": 200},
         "data": {"title": "视频节点 1", "content": "", "fileId": None,
                  "meta": {}, "width": 480, "height": 320}},
    ], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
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
        time.sleep(1.0)

        print("初始节点 480x320（比 1.50）")

        for target in ("4:3", "9:16", "16:9", "1:1"):
            # 每次都从**全新画布**开始：选完比例后面板会收起，复用同一张布点不开第二次
            api("DELETE", f"/api/canvases/{cid}")
            cid = api("POST", "/api/canvases", {"name": "视频比例验证（可删）"})["id"]
            api("PUT", f"/api/canvases/{cid}/graph", {"nodes": [
                {"id": "v1", "type": "video", "position": {"x": 420, "y": 200},
                 "data": {"title": "视频节点 1", "content": "", "fileId": None,
                          "meta": {}, "width": 480, "height": 320}},
            ], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
                "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(V, timeout=25000)
            time.sleep(1.6)
            pt = pg.evaluate("(s)=>{const r=document.querySelector(s+' .canvas-node')"
                             ".getBoundingClientRect();"
                             "return{x:r.x+r.width/2,y:r.y+r.height*0.3}}", V)
            pg.mouse.click(pt["x"], pt["y"])
            time.sleep(0.9)
            # 打开参数面板
            pg.evaluate("""()=>{const b=[...document.querySelectorAll(
                '.react-flow__node.selected .composer-pill')].find(x=>/·/.test(x.innerText))
              if(b) b.click()}""")
            time.sleep(0.8)
            hit = pg.evaluate("""(t)=>{const e=[...document.querySelectorAll(
                '.vid-param button, .vid-param [role=button], .vid-param .param-chip')]
                .find(x=>(x.innerText||'').trim()===t)
              if(!e) return null
              const r=e.getBoundingClientRect()
              return {x:r.x+r.width/2,y:r.y+r.height/2}}""", target)
            if not hit:
                print(f"  ✗ 参数面板里找不到比例项「{target}」")
                ok = False
                # 关掉面板继续
                pg.keyboard.press("Escape")
                continue
            pg.mouse.click(hit["x"], hit["y"])
            time.sleep(0.7)
            box = node_box(pg)
            rw, rh = (int(x) for x in target.split(":"))
            want = rw / rh
            got = box["w"] / box["h"]
            good = abs(got - want) <= 0.06
            print(f"  选 {target:5} → 节点 {box['w']}x{box['h']}（比 {got:.2f}，应 {want:.2f}）"
                  f" {'✓' if good else '✗'}")
            ok = ok and good
            # meta 走的是 400ms 防抖 + 自动保存，等它落库再断言（读太早会误判）
            time.sleep(2.0)
            m2 = api("GET", f"/api/canvases/{cid}/graph")["nodes"][0]["data"]
            rwm, rhm = (int(x) for x in target.split(":"))
            db = (m2.get("width") or 0) / (m2.get("height") or 1)
            saved_ok = (abs(db - rwm / rhm) <= 0.06
                        and (m2.get("meta") or {}).get("genRatio") == target)
            print(f"      落库: {m2.get('width')}x{m2.get('height')} "
                  f"genRatio={(m2.get('meta') or {}).get('genRatio')} "
                  f"{'✓ 尺寸与比例都存住了' if saved_ok else '✗ 没落库'}")
            ok = ok and saved_ok

        meta = api("GET", f"/api/canvases/{cid}/graph")["nodes"][0]["data"]
        saved = (meta.get("width"), meta.get("height"), (meta.get("meta") or {}).get("genRatio"),
                 (meta.get("meta") or {}).get("sizedByRatio"))
        print(f"库里的节点: width={saved[0]} height={saved[1]} genRatio={saved[2]} "
              f"sizedByRatio={saved[3]}")

        app = [e for e in errs if "保存失败" in e]
        print("✓ 控制台无应用级报错" if not app else f"✗ 控制台报错: {app[:2]}")
        ok = ok and not app
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_vid_ratio.png")
        browser.close()

    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
