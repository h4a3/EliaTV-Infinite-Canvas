# -*- coding: utf-8 -*-
"""QA · L5 真实生成（**会消耗豆包额度**：1 张图 + 1 条 5 秒视频）。

走**真实 UI**：打开 QA 画布 → 点图片节点 → 输入提示词 → 点发送 → 等出图；
再点视频节点 → 5 秒 → 发送 →（若出现「等你确认」就点「确定生成」）→ 等出片。
最后校验：文件落盘、节点 fileId、页面 <img>/<video> 真的加载出来。
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CID = open("tests/qa_canvas_id.txt", encoding="utf-8").read().strip()
c = httpx.Client(trust_env=False, timeout=40)
ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


def tasks():
    return c.get(f"{BASE}/api/tasks?canvas_id={CID}").json().get("tasks", [])


def node_data(nid):
    for n in c.get(f"{BASE}/api/canvases/{CID}/graph").json()["nodes"]:
        if n["id"] == nid:
            return n.get("data") or {}
    return {}


POS = """(nid)=>{
  const e=document.querySelector('.react-flow__node[data-id="'+nid+'"]');
  if(!e) return null;
  const r=e.getBoundingClientRect();
  return {x: r.left + r.width/2, y: r.top + 20, l:r.left, t:r.top, w:r.width, h:r.height};
}"""

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 950})
    pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{CID}")
    pg.wait_for_selector(".canvas-node", timeout=30000)
    time.sleep(3)

    def click_node(nid, dy=20):
        p = pg.evaluate(POS, nid)
        if not p:
            return False
        pg.mouse.click(p["x"], p["t"] + dy)
        time.sleep(0.8)
        return True

    # ── L5-01 真实生图 ────────────────────────────────────────────────
    print("① 真实生图（图片节点）")
    check("点到图片节点", click_node("img-base"))
    ta = pg.query_selector(".node-composer textarea")
    check("composer 输入框出现", ta is not None)
    if ta:
        ta.fill("一只橘猫坐在窗台上，阳光洒进来，写实摄影")
        time.sleep(0.3)
        btn = pg.query_selector('button.composer-send[title^="生成图片"]')
        check("发送按钮存在", btn is not None)
        if btn:
            btn.click()
            print("   已提交，等出图（最多 150s）…")
            t0 = time.time()
            got = None
            while time.time() - t0 < 150:
                time.sleep(5)
                mine = [t for t in tasks() if t.get("source_node_id") == "img-base"]
                if mine:
                    st = mine[0].get("status")
                    if st in ("done", "failed"):
                        got = mine[0]
                        break
            if got:
                print(f"   任务 {got['id']} → {got['status']}")
                check("生图成功", got["status"] == "done", str(got.get("error") or "")[:100])
                fid = got.get("file_id")
                check("结果带 file_id", bool(fid), str(fid))
                if fid:
                    raw = c.get(f"{BASE}/api/files/{fid}/raw")
                    check("文件可访问且非空", raw.status_code == 200 and len(raw.content) > 1024,
                          f"{raw.status_code} {len(raw.content)}B")
                time.sleep(3)
                d = node_data("img-base")
                check("节点已绑定 fileId", d.get("fileId") == fid, str(d.get("fileId")))
                shown = pg.evaluate("""()=>{
                    const n=document.querySelector('.react-flow__node[data-id="img-base"]');
                    const i=n&&n.querySelector('img');
                    return i? i.naturalWidth : 0;}""")
                check("页面 <img> 真的出画面", shown and shown > 0, f"naturalWidth={shown}")
            else:
                check("生图任务完成", False, "150s 内没有结论文本")

    # ── L5-02 真实生视频（5 秒）───────────────────────────────────────
    print("\n② 真实生视频 5 秒（视频节点）")
    check("点到视频节点", click_node("vid-base"))
    ta2 = pg.query_selector(".node-composer textarea")
    check("composer 输入框出现", ta2 is not None)
    if ta2:
        ta2.fill("让画面动起来，镜头缓慢推近")
        time.sleep(0.3)
        btn2 = pg.query_selector('button.composer-send[title^="开始生成"]')
        check("发送按钮存在", btn2 is not None)
        if btn2:
            btn2.click()
            print("   已提交，等豆包（最多 400s；若出现「确定生成」会自动点）…")
            t0 = time.time()
            clicked_confirm = False
            got2 = None
            while time.time() - t0 < 400:
                time.sleep(5)
                # 出现「确定生成」就点（模拟用户操作）
                if not clicked_confirm:
                    cb = pg.query_selector('button[title="把确认发给豆包，任务正式开始生成"]')
                    if cb:
                        cb.click()
                        clicked_confirm = True
                        print("   检测到「等你确认」→ 已点「确定生成」")
                mine = [t for t in tasks() if t.get("source_node_id") == "vid-base"]
                if mine and mine[0].get("status") in ("done", "failed"):
                    got2 = mine[0]
                    break
            if got2:
                print(f"   任务 {got2['id']} → {got2['status']}")
                check("生视频成功", got2["status"] == "done",
                      str(got2.get("error") or "")[:140])
                fid2 = got2.get("file_id")
                check("结果带 file_id", bool(fid2), str(fid2))
                if fid2:
                    raw = c.get(f"{BASE}/api/files/{fid2}/raw")
                    check("视频文件可访问且非空",
                          raw.status_code == 200 and len(raw.content) > 100_000,
                          f"{raw.status_code} {len(raw.content)}B")
                time.sleep(4)
                d2 = node_data("vid-base")
                check("节点已绑定 fileId", d2.get("fileId") == fid2, str(d2.get("fileId")))
                vw = pg.evaluate("""()=>{
                    const n=document.querySelector('.react-flow__node[data-id="vid-base"]');
                    const v=n&&n.querySelector('video');
                    return v? {w:v.videoWidth, h:v.videoHeight} : null;}""")
                check("页面 <video> 解码出画面", bool(vw and vw.get("w")),
                      str(vw))
            else:
                check("生视频任务完成", False, "400s 内无结论")
    b.close()

print("\n" + "=" * 46)
print("L5 真实生成 全部通过 ✓" if ok else "L5 有失败项 ✗")
