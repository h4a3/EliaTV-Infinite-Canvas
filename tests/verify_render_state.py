# -*- coding: utf-8 -*-
"""检查用户真实画布上每个「有 fileId」的节点：图片/视频到底渲染出来没有。
⚠️ 之前 verify_shot.py 里点击选中后截图，发现 nmvb494i7uk4 显示成空占位 ——
   需要确认那是「点击导致的暂时态」还是「真的没渲染」。
   这里**不点击**，纯只读检查。
"""
import time, json, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"

JS = """(id) => {
  const e = document.querySelector('.react-flow__node[data-id="' + id + '"]');
  if (!e) return null;
  const img = e.querySelector('img');
  const vid = e.querySelector('video');
  const empty = e.querySelector('.node-empty');
  const composer = e.querySelector('.node-composer');
  return {
    hasImg: !!img,
    imgOK: img ? (img.complete && img.naturalWidth > 0) : null,
    imgNat: img ? (img.naturalWidth + 'x' + img.naturalHeight) : null,
    imgSrcTail: img ? (img.currentSrc || img.src || '').slice(-24) : null,
    imgRect: img ? (Math.round(img.getBoundingClientRect().width) + 'x'
                    + Math.round(img.getBoundingClientRect().height)) : null,
    hasVideo: !!vid,
    vidReady: vid ? vid.readyState : null,
    vidWH: vid ? (vid.videoWidth + 'x' + vid.videoHeight) : null,
    hasEmpty: !!empty,
    hasComposer: !!composer,
    txt: (e.innerText || '').replace(/\\s+/g, ' ').slice(0, 46),
  };
}"""

g = json.loads(urllib.request.urlopen(f"{BASE}/api/canvases/{CANVAS}/graph", timeout=60).read())
targets = [(n["id"], n["type"], n["data"]["fileId"])
           for n in g["nodes"]
           if not n["id"].startswith("ghost_") and (n.get("data") or {}).get("fileId")]

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=30000)
    time.sleep(6.5)

    for nid, typ, fid in targets:
        r = pg.evaluate(JS, nid)
        if not r:
            print(f"{nid}: 不在 DOM"); continue
        flag = "✓" if (r["imgOK"] or r["vidReady"]) else "✗ 未渲染"
        print(f"{flag} {typ:6} {nid} fid={fid}")
        print(f"      img={r['hasImg']}/{r['imgOK']} {r['imgNat'] or ''} rect={r['imgRect']} "
              f"vid={r['hasVideo']}/{r['vidReady']} {r['vidWH'] or ''}")
        print(f"      空占位={r['hasEmpty']}  输入框={r['hasComposer']}  文本={r['txt']!r}")
    b.close()
