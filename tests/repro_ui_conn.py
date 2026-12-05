# -*- coding: utf-8 -*-
"""真实 UI 路径复现：
  1) 建空画布 → 用工具条新建「文本节点」和「图片节点」
  2) 从文本节点右锚点拖一条线到图片节点左锚点
  3) 双击图片节点标题叫出对话框，看文本胶囊在不在
只读验证（临时画布用完删掉）。
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
_cli = httpx.Client(trust_env=False, timeout=60)

def http(m, p, body=None):
    r = _cli.request(m, BASE + p, json=body); r.raise_for_status(); return r.json()

c = http("POST", "/api/canvases", {"name": "_tmp_uiconn", "ratio": "16:9"})
CID = c["id"]

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
        pg.goto(f"{BASE}/#/c/{CID}")
        pg.wait_for_selector(".react-flow", timeout=30000)
        time.sleep(3.5)

        # 找新建节点的入口
        btns = pg.evaluate("""()=>Array.from(document.querySelectorAll('button'))
          .map(b=>({t:(b.title||b.textContent||'').trim().slice(0,20), c:b.className.slice(0,40)}))
          .filter(x=>x.t)""")
        print("工具条按钮:", [x['t'] for x in btns][:30])

        # 直接用键盘/菜单不确定，先看有没有「文本节点」字样
        hit = pg.evaluate("""()=>Array.from(document.querySelectorAll('button'))
          .filter(b=>/文本|图片|新建/.test(b.title||b.textContent||''))
          .map(b=>b.title||b.textContent.trim())""")
        print("相关按钮:", hit)
        b.close()
finally:
    http("DELETE", f"/api/canvases/{CID}")
    print("临时画布已删除")
