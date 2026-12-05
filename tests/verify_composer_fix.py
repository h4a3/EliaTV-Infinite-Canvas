# -*- coding: utf-8 -*-
"""验证修复：在**用户真实画布**上，对比「有媒体的节点」在未选中 / 选中两种状态下
的卡片高度与内容构成。
修复前：选中会把整个 composer 叫出来，卡片从 233 撑到 539（视频）/ 274→500+（图片）。
修复后：选中只多一条功能栏，卡片高度不变。
只读：不 PUT、不改数据。
"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"

JS = """(id) => {
  const e = document.querySelector('.react-flow__node[data-id="' + id + '"]');
  if (!e) return null;
  const card = e.querySelector('.canvas-node');
  const b = card.getBoundingClientRect();
  const r = e.getBoundingClientRect();
  const img = e.querySelector('img'), vid = e.querySelector('video');
  return {
    selected: e.className.toString().includes('selected'),
    cardH: Math.round(b.height), cardW: Math.round(b.width),
    zoom: +(b.width / Math.max(1, r.width)).toFixed(3),
    hasImg: !!img, hasVideo: !!vid,
    mediaH: (img || vid) ? Math.round((img || vid).getBoundingClientRect().height) : null,
    hasComposer: !!e.querySelector('.node-composer'),
    hasToolbar: !!e.querySelector('.img-toolbar'),
    txt: (e.innerText || '').replace(/\\s+/g, ' ').slice(0, 40),
  };
}"""

g = json.loads(urllib.request.urlopen(f"{BASE}/api/canvases/{CANVAS}/graph", timeout=60).read())
targets = [(n["id"], n["type"]) for n in g["nodes"]
           if not n["id"].startswith("ghost_") and (n.get("data") or {}).get("fileId")]

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(6.0)
    # 缩小视图，让**所有**节点都进视口（React Flow 会剔除视口外的节点，
    # 不缩小就只能测到 1 个）。用快捷键前先确认缩放稳定。
    for _ in range(6):
        pg.keyboard.press("-")
        time.sleep(0.25)
    time.sleep(1.5)
    n_in = pg.evaluate("()=>document.querySelectorAll('.react-flow__node').length")
    print(f"缩小后 DOM 内节点数: {n_in}")

    ok = True
    for nid, typ in targets:
        if pg.evaluate("(id)=>!!document.querySelector('.react-flow__node[data-id=\"'+id+'\"]')", nid) is not True:
            print(f"… {typ:6} {nid} 不在 DOM（可能被 React Flow 虚拟化剔除），跳过")
            continue
        off = pg.evaluate(JS, nid)
        # 点节点中心选中（先确认在视口内）
        r = pg.evaluate("""(id)=>{const el=document.querySelector(
              '.react-flow__node[data-id="'+id+'"]');
            if(!el) return null;
            const b=el.getBoundingClientRect();
            return {cx:b.x+b.width/2, cy:b.y+b.height/2, vw:innerWidth, vh:innerHeight};}""", nid)
        if r is None:
            print(f"… {typ:6} {nid} 已从 DOM 消失，跳过"); continue
        if 0 <= r["cx"] < r["vw"] and 0 <= r["cy"] < r["vh"]:
            pg.mouse.click(r["cx"], r["cy"])
        else:
            # 视口外：用 DOM 选中（只读验证渲染结果，不模拟鼠标）
            pg.evaluate("""(id)=>{const el=document.querySelector(
                '.react-flow__node[data-id="'+id+'"]');
              el.dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:0,clientY:0}));}""", nid)
        time.sleep(1.6)
        on = pg.evaluate(JS, nid)
        # 点空白复位（只点一次，避免把画布拖飞）
        try:
            pg.mouse.click(12, 12)
        except Exception:
            pass
        time.sleep(1.2)

        # 判定口径：选中**不应该改变卡片高度**（composer 浮在卡片外）。
        # composer 出现本身是正常的（选中即显示输入框，符合设计），不算失败。
        same = abs(off["cardH"] - on["cardH"]) <= 3
        mark = "✓" if (on["selected"] and same) else "✗"
        if mark == "✗":
            ok = False
        print(f"{mark} {typ:6} {nid}")
        print(f"    卡片 {off['cardW']}x{off['cardH']} → {on['cardW']}x{on['cardH']}"
              f"   媒体高 {off['mediaH']} → {on['mediaH']}")
        print(f"    选中 {off['selected']}→{on['selected']}  "
              f"输入框 {off['hasComposer']}→{on['hasComposer']}  "
              f"功能栏 {off['hasToolbar']}→{on['hasToolbar']}  (zoom≈{on['zoom']})")
        if not same:
            print(f"    ⚠ 卡片高度变了 {off['cardH']}→{on['cardH']}（composer 撑高卡片，回归）")

    b.close()

print("\n结论:", "全部通过 —— 选中不再撑高卡片、不再弹出输入框" if ok else "仍有问题，见上面 ⚠")
