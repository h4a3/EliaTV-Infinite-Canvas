# -*- coding: utf-8 -*-
"""验证连线显示开关：
  ① 首次进入（无 localStorage 记录）→ 连线可见、无提示
  ② 关闭 → 连线隐藏 + 出现「连线已隐藏」提示 + 橙色警示
  ③ 刷新（状态持久化）→ 仍是关闭 + 弹 toast 告知用户
  ④ 恢复 → 连线可见、提示消失
"""
import time, httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
CANVAS = "ecb208ce9754"

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1500, "height": 1000})
    pg = ctx.new_page()
    pg.goto(f"{BASE}/index.html?v={int(time.time())}"); time.sleep(0.5)
    pg.goto(f"{BASE}/#/c/{CANVAS}")
    pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(5.0)

    def probe(tag):
        r = pg.evaluate("""()=>({
          hiddenCls: !!document.querySelector('.edges-hidden'),
          stored: localStorage.getItem('cv.edgesVisible'),
          toast: (()=>{const t=document.querySelector('.react-flow__pane');
            return document.body.innerText.includes('连线当前是隐藏状态');})(),
          warn: document.body.innerText.includes('连线已隐藏'),
          btnCls: (()=>{const b=[...document.querySelectorAll('button')]
            .find(x=>(x.title||'').includes('节点连线'));
            return b? {title:b.title, hasAmber:b.className.includes('amber')}:null;})(),
        })""")
        print(f"  {tag}: {r}")
        return r

    print("① 首次进入（localStorage 为空）:")
    a = probe("结果")
    print("   →", "✓ 连线可见" if not a["hiddenCls"] else "✗ 连线被隐藏")

    print("\n② 点开关关闭:")
    pg.evaluate("""()=>{const b=[...document.querySelectorAll('button')]
      .find(x=>(x.title||'').includes('节点连线')); b&&b.click();}""")
    time.sleep(1.2)
    c = probe("结果")
    print("   →", "✓ 已隐藏" if c["hiddenCls"] else "✗ 未隐藏",
          "|", "✓ 有橙色警示" if c["warn"] else "✗ 无警示")

    print("\n③ 刷新（验证持久化 + toast 提示）:")
    pg.reload(); pg.wait_for_selector(".canvas-node", timeout=30000); time.sleep(4.5)
    d = probe("结果")
    print("   →", "✓ 状态已记住" if d["hiddenCls"] else "✗ 状态丢失",
          "|", "✓ 弹了提示" if d["toast"] else "✗ 无提示")

    print("\n④ 点开关恢复:")
    pg.evaluate("""()=>{const b=[...document.querySelectorAll('button')]
      .find(x=>(x.title||'').includes('节点连线')); b&&b.click();}""")
    time.sleep(1.2)
    e = probe("结果")
    print("   →", "✓ 连线已恢复" if not e["hiddenCls"] else "✗ 仍隐藏")
    pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_edges_fix.png")
    b.close()
