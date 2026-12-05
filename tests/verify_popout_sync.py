# -*- coding: utf-8 -*-
"""验证四个用户实测报的 bug（22:46）：

  ① 图片/视频节点点「放大」→ 在浮层里点输入框**不跳回画布、浮层不消失**
  ② 浮层里输入的内容**实时同步**回节点输入框
  ③ 文本节点从**编辑态**打开全屏 → 输入内容**同步**回编辑框（此前 draft≠text 不同步）
  ④ 文本节点全屏放大时**节点下面那个 composer 必须隐藏**（用户明确要求）

根因（都出在 `useCloseEditOnOutside` 与两个 state 上）：
  · 该 hook 只认 `.canvas-node` 内部，而放大浮层是 portal 到 body 的
    → 点浮层被当成「点外部」→ 立刻关闭 → 「点编辑毫无反应 / 跳回画布」
  · 图片/视频节点的 composer 挂在 `selected` 上，浮层里一点 → 取消选中 →
    composer 卸载 → **浮层跟着一起没了**（浮层是它的子组件）
  · 文本节点 composer 写 `draft`、节点内容是 `text`，全屏层也写 `draft`，
    于是「放大层 ↔ 编辑框」不同步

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


def sel_center(pg, sel):
    return pg.evaluate("s=>{const e=document.querySelector(s);if(!e)return null;"
                       "const r=e.getBoundingClientRect();"
                       "return{x:r.x+r.width/2,y:r.y+r.height/2}}", sel)


def main():
    ok = True
    src = upload((300, 220), (190, 120, 90), "全屏同步上游图.png")
    cid = api("POST", "/api/canvases", {"name": "全屏同步验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph", {"nodes": [
        {"id": "src", "type": "image", "position": {"x": 60, "y": 120},
         "data": {"title": "上游图", "content": "", "fileId": src,
                  "meta": {}, "width": 320, "height": 230}},
        {"id": "img", "type": "image", "position": {"x": 540, "y": 120},
         "data": {"title": "图片节点 1", "content": "", "fileId": None,
                  "meta": {}, "width": 520, "height": 330}},
        {"id": "vid", "type": "video", "position": {"x": 540, "y": 640},
         "data": {"title": "视频节点 1", "content": "", "fileId": None,
                  "meta": {}, "width": 520, "height": 330}},
        {"id": "txt", "type": "text", "position": {"x": 1120, "y": 120},
         "data": {"title": "文本节点 1", "content": "已经写好的内容", "meta": {}}},
        # ⚠️ 空文本节点：只有**空**的文本节点才挂「首次 composer」
        #   （nodes.tsx：`selected && !editing && !editMode && !touched && !fromAI`，
        #    有内容的节点按设计不挂）→ 测「放大编写」按钮必须用空节点。
        {"id": "txt2", "type": "text", "position": {"x": 1120, "y": 460},
         "data": {"title": "文本节点 2", "content": "", "meta": {}}},
    ], "edges": [{"id": "e1", "source": "src", "target": "img"}],
        "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

    with sync_playwright() as p:
        browser = p.chromium.launch()
        errs = []

        # ── 图片 / 视频节点：①② ──
        for nid, label in (("img", "图片"), ("vid", "视频")):
            pg = browser.new_page(viewport={"width": 1500, "height": 1000})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"{BASE}/#/c/{cid}")
            pg.wait_for_selector(f".react-flow__node[data-id='{nid}'] .canvas-node",
                                 state="attached", timeout=25000)
            time.sleep(2.5)
            node = f".react-flow__node[data-id='{nid}']"
            b = pg.evaluate("s=>{const e=document.querySelector(s+' .canvas-node');"
                            "const r=e.getBoundingClientRect();"
                            "return{x:r.x+r.width/2,y:r.y+r.height*0.3}}", node)
            pg.mouse.click(b["x"], b["y"])
            time.sleep(1.6)

            btn = pg.evaluate("""s=>{const w=document.querySelector(s+' .ref-input');
                if(!w)return null;
                /* ⚠️⚠️ 放大按钮现在挂在**参考图那一排的最右端**（.composer-expand），
                   不再是 .ref-input 的兄弟节点 → 以前只找 parentElement 找不到。
                   ✅ 从**整个节点**里找 title 含「放大」的 .composer-expand。 */
                const bt=[...document.querySelectorAll(s+' button.composer-expand')]
                  .find(x=>(x.title||'').includes('放大'));
                if(!bt)return null;const r=bt.getBoundingClientRect();
                return{x:r.x+r.width/2,y:r.y+r.height/2}}""", node)
            if not btn:
                print(f"{label}节点 放大按钮: ✗ 没找到")
                ok = False
                pg.close()
                continue
            pg.mouse.click(btn["x"], btn["y"])
            time.sleep(1.3)

            # ① 点浮层里的输入框 —— 不能跳回画布、浮层不能消失
            ta = pg.query_selector("[data-prompt-expand] textarea")
            if not ta:
                print(f"{label}节点 ① 浮层输入框: ✗ 浮层里没有 textarea")
                ok = False
                pg.close()
                continue
            tb = ta.bounding_box()
            pg.mouse.click(tb["x"] + 40, tb["y"] + 20)
            time.sleep(0.9)
            still = pg.evaluate("()=>!!document.querySelector('[data-prompt-expand]')")
            node_sel = pg.evaluate("s=>document.querySelector(s).classList.contains('selected')",
                                   node)
            # 浮层撑着节点 → 节点**应该仍是选中态**（之前会被取消选中导致
            # composer 连浮层一起卸载，所以用户看到「点编辑毫无反应」）
            g1 = still and node_sel
            print(f"{label}节点 ① 点浮层输入框 → 浮层还在={still} 节点仍选中={node_sel}",
                  "✓ 不跳回画布" if g1 else "✗")
            ok = ok and g1

            # ② 输入内容实时同步
            pg.keyboard.type("浮层里写的提示词")
            time.sleep(0.9)
            outer = pg.evaluate("s=>{const t=document.querySelector(s+' .ref-input-ta');"
                                "return t?t.value:''}", node)
            g2 = "浮层里写的提示词" in (outer or "")
            print(f"   ② 实时同步: {str(outer)[:40]!r}", "✓" if g2 else "✗ 不同步")
            ok = ok and g2
            pg.screenshot(path=f"E:/EliaTV-Infinite-Canvas/tests/_popout_{nid}.png")
            pg.keyboard.press("Escape")
            time.sleep(0.8)
            pg.close()

        # ── 文本节点：③④ ──
        pg = browser.new_page(viewport={"width": 1600, "height": 1050})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".react-flow__node[data-id='txt'] .canvas-node",
                             state="attached", timeout=25000)
        time.sleep(2.5)
        node = ".react-flow__node[data-id='txt']"

        # 有内容 → 选中后走 composer；点 composer 的放大按钮
        b = pg.evaluate("s=>{const e=document.querySelector(s+' .canvas-node');"
                        "const r=e.getBoundingClientRect();"
                        "return{x:r.x+r.width/2,y:r.y+r.height*0.4}}", node)
        pg.mouse.click(b["x"], b["y"])
        time.sleep(1.5)
        # ⚠️⚠️ 「放大编写」按钮在**空文本节点的首次 composer** 上
        #    （有内容的文本节点按设计不挂首次 composer → 找不到按钮）。
        #    而且**不能**进编辑态：进编辑态后首次 composer 整个卸载，按钮更找不到。
        # ✅ 用空的 txt2 节点：点一下选中 → 找 .composer-expand。
        node2 = ".react-flow__node[data-id='txt2']"
        b2 = pg.evaluate("s=>{const e=document.querySelector(s+' .canvas-node');"
                         "const r=e.getBoundingClientRect();"
                         "return{x:r.x+r.width/2,y:r.y+r.height*0.4}}", node2)
        pg.mouse.click(b2["x"], b2["y"])
        time.sleep(1.5)
        btn = pg.evaluate("s=>{const e=document.querySelector(s+' .composer-expand');"
                          "if(!e)return null;const r=e.getBoundingClientRect();"
                          "return{x:r.x+r.width/2,y:r.y+r.height/2}}", node2)
        if btn:
            pg.mouse.click(btn["x"], btn["y"])
            time.sleep(1.3)
            # ④ 全屏时 composer 必须隐藏
            comp = pg.evaluate("s=>!!document.querySelector(s+' .node-composer')", node2)
            panel = pg.evaluate("()=>!!document.querySelector('.fs-panel')")
            g4 = panel and not comp
            print(f"③ 全屏弹窗={panel} 节点 composer 还在={comp}",
                  "✓ 已隐藏" if g4 else "✗ 还在显示")
            ok = ok and g4
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_text_fullscreen.png")
            pg.keyboard.press("Escape")
            time.sleep(0.8)
        else:
            print("③ composer 放大按钮: ✗ 没找到")
            ok = False

        # ③ 编辑态 → 全屏 → 内容同步回编辑框
        # 点空白退出 → 双击进编辑态
        pane = pg.evaluate("()=>{const e=document.querySelector('.react-flow__pane');"
                           "const r=e.getBoundingClientRect();"
                           "return{x:r.x+60,y:r.y+r.height-60}}")
        pg.mouse.click(pane["x"], pane["y"])
        time.sleep(1.0)
        # 双击两次进编辑（原版要求连续双击两次）
        for _ in range(2):
            bb = pg.evaluate("s=>{const e=document.querySelector(s+' .canvas-node');"
                             "const r=e.getBoundingClientRect();"
                             "return{x:r.x+r.width/2,y:r.y+r.height*0.5}}", node)
            pg.mouse.dblclick(bb["x"], bb["y"])
            time.sleep(0.7)
        editing = pg.evaluate("s=>!!document.querySelector(s+' .edit-toolbar')", node)
        if not editing:
            print("③ 编辑态: ✗ 双击没进编辑态")
            ok = False
        else:
            fs = pg.evaluate("s=>{const b=[...document.querySelectorAll(s+' .et-btn')]"
                             ".find(x=>(x.title||'').includes('全屏'));"
                             "if(!b)return null;const r=b.getBoundingClientRect();"
                             "return{x:r.x+r.width/2,y:r.y+r.height/2}}", node)
            if not fs:
                print("   编辑态「全屏编辑」按钮: ✗ 没找到")
                ok = False
            else:
                pg.mouse.click(fs["x"], fs["y"])
                time.sleep(1.4)
                # ④ 放大弹窗开着时，**编辑框必须隐藏**（用户明确要求）
                hide_ta = not pg.evaluate(
                    "s=>!!document.querySelector(s+' .edit-ta')", node)
                hide_bar = not pg.evaluate(
                    "s=>!!document.querySelector(s+' .edit-toolbar')", node)
                g4 = hide_ta and hide_bar
                print(f"   ④ 放大时编辑框隐藏: 编辑框={not hide_ta and '在' or '已隐藏'} "
                      f"工具条={not hide_bar and '在' or '已隐藏'}",
                      "✓ 都藏了" if g4 else "✗ 还在显示")
                ok = ok and g4
                pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_text_edit_hidden.png")
                ta2 = pg.query_selector(".fs-panel textarea")
                if ta2:
                    bb2 = ta2.bounding_box()
                    pg.mouse.click(bb2["x"] + 40, bb2["y"] + 20)
                    time.sleep(0.4)
                    # ⚠️ 必须把光标移到**末尾**：鼠标点在哪就插在哪
                    # （实测点中间 → 值变成「已经写ZZ全屏补写好的内容」）
                    pg.evaluate("()=>{const t=document.querySelector('.fs-panel textarea');"
                                "t.focus();const n=t.value.length;t.setSelectionRange(n,n)}")
                    time.sleep(0.3)
                    pg.keyboard.type("全屏里补写的字")
                    time.sleep(0.8)
                    pg.keyboard.press("Escape")
                    time.sleep(1.0)
                    # ⚠️ 要读 `.edit-ta`（编辑态那个 textarea）的值 ——
                    #    读 `.node-body` 的 innerText 会把工具条按钮文字
                    #    （H1 H2 H3 ¶ B I …）一起读进来，误判成「没同步」。
                    body = pg.evaluate("s=>{const t=document.querySelector(s+' .edit-ta');"
                                       "return t?t.value:''}", node)
                    still_edit = pg.evaluate(
                        "s=>!!document.querySelector(s+' .edit-toolbar')", node)
                    g3 = ("全屏里补写的字" in body) and still_edit
                    print(f"   ③ 全屏输入同步回编辑框: {'✓' if g3 else '✗ 不同步'}"
                          f"  编辑框值={body[:44]!r}  仍在编辑态={still_edit}")
                    ok = ok and g3
                else:
                    print("   ③ 全屏 textarea: ✗ 没找到")
                    ok = False
                pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_text_sync_after.png")
        pg.close()

        print("控制台无报错" if not errs else f"控制台报错: {errs[:2]}")
        ok = ok and not errs
        browser.close()

    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
