# -*- coding: utf-8 -*-
"""全量布局诊断：5 种节点 × 各自状态，一次性量完。
输出每个节点的四层结构 + 自动挑出「异常项」，避免人眼从一堆数字里找。
"""
import json, time, urllib.request
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"


def api(m, p, b=None, t=120):
    d = json.dumps(b).encode() if b is not None else None
    rq = urllib.request.Request(BASE + p, data=d,
                                headers={"Content-Type": "application/json"}, method=m)
    with urllib.request.urlopen(rq, timeout=t) as r:
        return json.loads(r.read() or b"{}")


files = api("GET", "/api/files").get("files") or []
imgs = [f for f in files if f.get("kind") == "image"]
vids = [f for f in files if f.get("kind") == "video"]
auds = [f for f in files if f.get("kind") == "audio"]

N = []
x, y = 40, 40


def add(nid, typ, data):
    global x, y
    N.append({"id": nid, "type": typ, "position": {"x": x, "y": y}, "data": data})
    x += 460
    if x > 1400:
        x, y = 40, y + 420


# 文本
add("t_new", "text", {"title": "文本", "content": "", "meta": {}})
add("t_full", "text", {"title": "文本", "content": "镜头从右下角缓缓推近，少女立于桃花树下。", "meta": {}})
# 图片
if imgs:
    add("i_full", "image", {"title": "图片", "content": "古风女子", "fileId": imgs[0]["id"],
                            "meta": {}, "width": 340, "height": 220})
add("i_empty", "image", {"title": "图片", "content": "", "meta": {}})
# 视频
if vids:
    add("v_full", "video", {"title": "视频", "content": "少女回眸", "fileId": vids[0]["id"],
                            "meta": {}, "width": 340, "height": 220})
add("v_empty", "video", {"title": "视频", "content": "", "meta": {}})
# 音频
add("a_new", "audio", {"title": "音频", "content": "", "meta": {}})
if auds:
    add("a_full", "audio", {"title": "音频", "content": "", "fileId": auds[0]["id"], "meta": {}})
# 脚本
add("s_new", "script", {"title": "脚本", "content": "", "meta": {}})
add("s_full", "script", {"title": "脚本", "content": "场景1：桃花树下，少女回眸。\n场景2：镜头推近，眼神特写。",
                         "meta": {}, "rows": [
                             {"shot": "1", "desc": "桃花树下", "dur": "3s"},
                             {"shot": "2", "desc": "眼神特写", "dur": "2s"}]})

cid = api("POST", "/api/canvases", {"name": "全量布局诊断（可删）"})["id"]
api("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": N, "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 0.5},
    "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
print("画布:", cid, "节点数:", len(N))

JS = """() => {
  const out = [];
  document.querySelectorAll('.react-flow__node').forEach(n => {
    const id = n.getAttribute('data-id');
    const card = n.querySelector('.canvas-node');
    if (!card) { out.push({id, missing:true}); return; }
    const cr = card.getBoundingClientRect();
    const rec = {id, cw:Math.round(cr.width), ch:Math.round(cr.height),
                 cls:card.className.toString(), boxes:[], issues:[]};
    const R = (el) => { const r = el.getBoundingClientRect();
      return {x:Math.round(r.x-cr.x), y:Math.round(r.y-cr.y),
              w:Math.round(r.width), h:Math.round(r.height),
              cx:Math.round(r.x+r.width/2-cr.x), cy:Math.round(r.y+r.height/2-cr.y)}; };
    card.querySelectorAll(':scope > *, .node-body, .node-media, .node-composer, img, video, audio').forEach(el => {
      const cls = el.tagName.toLowerCase()+'.'+el.className.toString().split(' ').slice(0,2).join('.');
      rec.boxes.push(Object.assign({cls}, R(el)));
    });
    // ---- 自动挑异常 ----
    const body = card.querySelector('.node-body');
    if (body) {
      const br = R(body);
      // ① body 底边没到卡片底边（内容没占满 / 底部多出空条）
      if (br.y + br.h < rec.ch - 3)
        rec.issues.push(`body 底部到 ${br.y+br.h}，卡片底 ${rec.ch} → 底部空 ${rec.ch-(br.y+br.h)}px`);
      // ② body 比卡片还高（溢出）
      if (br.y + br.h > rec.ch + 3)
        rec.issues.push(`body 底部 ${br.y+br.h} 超出卡片 ${rec.ch} → 溢出 ${br.y+br.h-rec.ch}px`);
    }
    // ③ 图片/视频是否填满 media
    const media = card.querySelector('.node-media');
    const vids = card.querySelectorAll('video');
    if (media && vids.length) {
      const mr = R(media), vr = R(vids[0]);
      if (vr.h < mr.h - 3) rec.issues.push(`video 高 ${vr.h} < media 高 ${mr.h} → 底部空 ${mr.h-vr.h}px`);
      if (vr.w < mr.w - 3) rec.issues.push(`video 宽 ${vr.w} < media 宽 ${mr.w} → 右侧空 ${mr.w-vr.w}px`);
    }
    // ④ 标题栏是否被卡片横向裁掉
    const t = card.querySelector('.node-title');
    if (t) {
      const tr = R(t);
      if (tr.w < rec.cw - 8) rec.issues.push(`标题栏宽 ${tr.w} < 卡片 ${rec.cw}（未铺满，right:2px 未生效？）`);
    }
    // ⑤ 卡片内容溢出卡片（overflow:visible 会画到外面）
    card.querySelectorAll('.node-composer, .img-toolbar, .edit-toolbar').forEach(el => {
      const rr = R(el);
      if (rr.y + rr.h > rec.ch + 6)
        rec.issues.push(`${el.className.toString().slice(0,20)} 底部 ${rr.y+rr.h} 超出卡片 ${rec.ch} → ${rr.y+rr.h-rec.ch}px`);
    });
    out.push(rec);
  });
  return out;
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1700, "height": 1100})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{cid}")
    pg.wait_for_selector(".canvas-node", state="attached", timeout=25000)
    time.sleep(4.5)
    res = pg.evaluate(JS)
    for r in res:
        if r.get("missing"):
            print(f"\n=== {r['id']}: 没有 .canvas-node！"); continue
        print(f"\n=== {r['id']}  卡片 {r['cw']}x{r['ch']}   [{r['cls']}]")
        for bx in r["boxes"]:
            print(f"    {bx['cls']:34} {bx['w']:4}x{bx['h']:<4} @({bx['x']},{bx['y']})")
        if r["issues"]:
            print("    ⚠ 问题：")
            for i in r["issues"]:
                print(f"       - {i}")
        else:
            print("    ✓ 无异常")
    pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_all_nodes.png")
    b.close()

print("\n截图: tests/_all_nodes.png")
print("画布:", cid)
