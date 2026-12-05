# -*- coding: utf-8 -*-
"""验证视频节点「生成中」的显示形态（用户 2026-10-17 要求）：

  1. 与图片节点一比一：**卡片正中一个胶囊**「生成中 N%」，不是卡片上方一行字；
  2. 那句「acc01（Admin，今日余量…）· 豆包等你确认… [取消]」**不在节点上显示**
     （只进日志）；
  3. 失败仍然要显示（不能连错误一起藏掉）；
  4. 刷新后若任务还在跑，「生成中」浮层要能**恢复**（否则用户看不到任何进度）。

做法：直接往库里插一条 running 的豆包任务，打开画布看渲染 —— 不联网、不消耗额度。
"""
import json
import pathlib
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
urllib.request.install_opener(build_opener(ProxyHandler({})))

from backend import db  # noqa: E402
from backend.db import execute, now  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

db.init()

BASE = "http://127.0.0.1:8100"
ok = True
TASK_ID = "__selftest_overlay__"


def check(name, cond, extra=""):
    global ok
    print(f"  {'✓' if cond else '✗'} {name}{(' — ' + str(extra)) if extra else ''}")
    if not cond:
        ok = False


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")


def put_task(cid, status, error=None):
    execute("DELETE FROM tasks WHERE id=?", (TASK_ID,))
    execute(
        "INSERT INTO tasks(id,canvas_id,source_node_id,provider,provider_task_id,"
        "status,params,result,error,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (TASK_ID, cid, "nvid1", "custom", "", status,
         json.dumps({"prompt": "x"}),
         json.dumps({"progress": "豆包· 等你确认：豆包要求先确认参数，已弹出网页",
                     "account_id": "acc01"}),
         error, now(), now()))


def main():
    cid = api("POST", "/api/canvases", {"name": "__overlay__"})["id"]
    print(f"临时画布 {cid}")
    try:
        api("PUT", f"/api/canvases/{cid}/graph", {
            "nodes": [{"id": "nvid1", "type": "video",
                       "position": {"x": 300, "y": 160},
                       "data": {"title": "视频节点 1", "width": 580, "height": 326}}],
            "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        })

        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1200, "height": 800})
            pg.goto(f"{BASE}/#/c/{cid}", wait_until="domcontentloaded")
            pg.evaluate("localStorage.setItem('ic-theme','dark')")

            # ── 用例1：任务 running → 刷新后应显示居中胶囊 ──
            put_task(cid, "running")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".react-flow__node", timeout=20000)
            pg.wait_for_timeout(5500)      # 轮询 3s 一轮，等它跑一次

            info = pg.evaluate("""() => {
              const card = document.querySelector('.canvas-node');
              if (!card) return null;
              // GenOverlay：absolute inset-0 的那层 + 里面的胶囊
              const ov = [...card.querySelectorAll('div')].find(
                d => getComputedStyle(d).position === 'absolute'
                     && d.className.includes('inset-0'));
              const pill = ov ? ov.querySelector('div') : null;
              const cardR = card.getBoundingClientRect();
              const pillR = pill ? pill.getBoundingClientRect() : null;
              return {
                overlay: !!ov,
                // 只取胶囊里的文字（不含整卡）
                pillText: pillR ? (pill.innerText || '').trim() : '',
                cardText: (card.innerText || ''),
                centeredX: pillR ? Math.abs((pillR.left + pillR.width / 2)
                                            - (cardR.left + cardR.width / 2)) < 8 : null,
                centeredY: pillR ? Math.abs((pillR.top + pillR.height / 2)
                                            - (cardR.top + cardR.height / 2)) < 12 : null,
              };
            }""")
            check("生成了遮罩层", bool(info and info["overlay"]), info)
            if info:
                check("胶囊文字是「生成中 …」", "生成中" in info["pillText"],
                      info["pillText"])
                check("胶囊水平居中", info["centeredX"] is True)
                check("胶囊垂直居中", info["centeredY"] is True)
                check("节点上没有账号/等你确认提示",
                      "今日余量" not in info["cardText"]
                      and "等你确认" not in info["cardText"],
                      info["cardText"][:80].replace("\n", " / "))

            # ── 用例2：失败时仍然要显示错误（不能一起藏进日志） ──
            print("\n=== 失败态仍要可见 ===")
            put_task(cid, "failed", error="豆包提示今日额度已用尽")
            pg.wait_for_timeout(4500)
            finfo = pg.evaluate("""() => {
              const card = document.querySelector('.canvas-node');
              return card ? (card.innerText || '') : '';
            }""")
            check("失败原因显示在节点上", "生成失败" in finfo, finfo[:80].replace("\n", " / "))
            b.close()
    finally:
        execute("DELETE FROM tasks WHERE id=?", (TASK_ID,))
        try:
            api("DELETE", f"/api/canvases/{cid}")
            print(f"已清理临时画布 {cid}")
        except Exception as e:  # noqa: BLE001
            print(f"清理失败: {e}")

    print("\n结果：" + ("全部通过" if ok else "有失败项"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
