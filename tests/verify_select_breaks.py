# -*- coding: utf-8 -*-
"""复现：选中一个「有图片」的节点后，图片是否消失 / 变成空占位。
⚠️ verify_render_state.py 已确认**不点击**时 5 张图全部正常（imgOK=True）；
   但 verify_shot.py 里点击选中 nmvb494i7uk4 后截图是空占位 —— 需要定位点击做了什么。
可能原因（待验证，不猜）：
  a) 选中触发 `openGen()` → genOpen → 有意隐藏媒体改显示 composer
  b) 选中的 mousedown 冒泡到 React Flow 触发了别的
  c) 点击落在某个按钮上（比如标题栏双击入口 / 魔杖）
"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"
NID = "nmvb494i7uk4"

JS = """(id) => {
  const e = document.querySelector('.react-flow__node[data-id="' + id + '"]');
  if (!e) return null;
  const img = e.querySelector('img');
  const empty = e.querySelector('.node-empty');
  const comp = e.querySelector('.node-composer');
  const card = e.querySelector('.canvas-node');
  return {
    selected: e.className.toString().includes('selected'),
    hasImg: !!img, imgOK: img ? (img.complete && img.naturalWidth > 0) : null,
    hasEmpty: !!empty, hasComposer: !!comp,
    cardCls: card ? card.className.toString() : null,
    txt: (e.innerText || '').replace(/\\s+/g, ' ').slice(0, 50),
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(6.0)

    node = pg.query_selector(f'.react-flow__node[data-id="{NID}"]')
    # ⚠️ scroll_into_view 对 React Flow 画布无效（页面本身不滚动，节点在 transform 里）。
    #    正解：用 React Flow 的 fitView 选中该节点，或直接算 viewport 的 translate。
    #    这里用官方 API：rf.setCenter（通过 window 上的实例）不可得时，
    #    退一步：把 .react-flow__viewport 的 transform 手动平移到视口中心。
    pg.evaluate("""(id) => {
      const n = document.querySelector('.react-flow__node[data-id="' + id + '"]');
      const vp = document.querySelector('.react-flow__viewport');
      const r = n.getBoundingClientRect();
      const cx = window.innerWidth / 2, cy = window.innerHeight / 2;
      const cur = vp.style.transform || '';
      const m = cur.match(/translate\\(([-\\d.]+)px,\\s*([-\\d.]+)px\\)/);
      const tx = m ? parseFloat(m[1]) : 0;
      const ty = m ? parseFloat(m[2]) : 0;
      vp.style.transform = 'translate(' + (tx + (cx - (r.x + r.width / 2))) + 'px,'
                                        + (ty + (cy - (r.y + r.height / 2))) + 'px) scale(1)';
    }""", NID)
    time.sleep(1.0)

    print("初始      :", json.dumps(pg.evaluate(JS, NID), ensure_ascii=False))

    card = pg.query_selector(f'.react-flow__node[data-id="{NID}"] .canvas-node')
    bb = card.bounding_box()
    vh = pg.viewport_size["height"]
    print(f"\n卡片屏幕坐标 x={bb['x']:.0f} y={bb['y']:.0f} "
          f"{bb['width']:.0f}x{bb['height']:.0f}  视口高={vh}")
    assert 0 <= bb["y"] and bb["y"] + bb["height"] <= vh, \
        f"卡片不在视口内（y={bb['y']:.0f}），点击会落空 —— 先修滚动再测"

    trials = [
        ("点图片中心",       bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2),
        ("点图片左上 1/4",   bb["x"] + bb["width"] * 0.25, bb["y"] + bb["height"] * 0.25),
        ("点标题栏(卡外上)", bb["x"] + 40, bb["y"] - 8),
    ]
    for label, x, y in trials:
        pg.mouse.click(x, y)
        time.sleep(1.5)
        r = pg.evaluate(JS, NID)
        print(f"{label:16} selected={r['selected']} img={r['hasImg']}/{r['imgOK']} "
              f"空占位={r['hasEmpty']} 输入框={r['hasComposer']}")
        print(f"{'':16} cardCls={r['cardCls']}")
        print(f"{'':16} 文本={r['txt']!r}")
        # 复位：点空白
        pg.mouse.click(30, 950)
        time.sleep(1.2)

    b.close()
