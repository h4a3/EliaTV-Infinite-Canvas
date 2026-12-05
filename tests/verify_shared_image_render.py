# -*- coding: utf-8 -*-
"""浏览器验证：画布上图片节点是否真的显示了（不是裂图）。

判据：`img.naturalWidth > 0` 才算真的加载出来了。
"""
import time
import sys
import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=30)

cv = c.post(BASE + "/api/canvases", json={"name": "_tmp_imgcheck", "ratio": "16:9"}).json()
cid = cv["id"]
# 两个节点共用同一个 file（模拟 preset 共享场景）
c.put(f"{BASE}/api/canvases/{cid}/graph", json={
    "nodes": [
        {"id": "s1", "type": "image", "position": {"x": -400, "y": -120},
         "data": {"title": "共享图1", "fileId": "preset-frame-start", "meta": {},
                  "width": 260, "height": 200}},
        {"id": "s2", "type": "image", "position": {"x": 100, "y": -120},
         "data": {"title": "共享图2", "fileId": "preset-frame-start", "meta": {},
                  "width": 260, "height": 200}},
    ],
    "edges": [], "viewport": {"x": 700, "y": 450, "zoom": 0.9}, "baseRevision": 0}).raise_for_status()


def file_state(fid):
    g = c.get(f"{BASE}/api/files/{fid}/raw")
    return g.status_code


ok = True

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{cid}")
        pg.wait_for_selector(".canvas-node", timeout=30000)
        time.sleep(3.5)

        st = pg.evaluate("""()=>{
            const out=[];
            document.querySelectorAll('.react-flow__node').forEach(n=>{
                n.querySelectorAll('img').forEach(img=>{
                    out.push({node: n.getAttribute('data-id'),
                              src: (img.getAttribute('src')||'').slice(0,46),
                              loaded: img.naturalWidth > 0, w: img.naturalWidth});
                });
            });
            return out;
        }""")
        print("页面上的 <img>:")
        for s in st:
            print(f"  node={s['node']:<4} loaded={s['loaded']} w={s['w']:<6} src={s['src']}")

        loaded = [s for s in st if s["loaded"]]
        print(f"\n加载成功 {len(loaded)}/{len(st)}")
        if not st:
            print("（没有 img 元素，节点可能还没渲染出图片）")
        else:
            ok = len(loaded) == len(st)

        # 关键回归：删掉其中一个共用节点，另一个必须还能显示
        print("\n删掉 s1（两个节点共用同一个文件）…")
        r = c.delete(f"{BASE}/api/canvases/{cid}/nodes/s1")
        print("  DELETE 返回", r.status_code, str(r.text)[:120])
        code = file_state("preset-frame-start")
        print(f"  文件 preset-frame-start 现在 HTTP {code}  "
              f"{'✓ 仍可取（没被误删）' if code == 200 else '✗ 被误标记删除'}")
        if code != 200:
            ok = False
        b.close()
finally:
    c.delete(f"{BASE}/api/canvases/{cid}")

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
