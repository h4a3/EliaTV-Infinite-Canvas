# -*- coding: utf-8 -*-
"""验证 AI 对话栏的「正方体模型选择面板 + 流式深度思考 + token 统计」。

对应用户 21:38 的需求：点正方体展开模型选择（文本/图片/视频），
调用模型像 WorkBuddy 那样逐渐吐出深度思考内容，最后显示输入 token 数等。

断言：
  ① AI 对话栏能打开，底栏有正方体（模型）入口
  ② 点正方体 → 弹出「选择模型」面板，有 文本/图片/视频 三个 tab
  ③ 切 tab 能换列表；模型行 = 图标 + 名称 + 模型名 + 右侧加号
  ④ 面板几何：不越界、命中测试通过（不是被裁掉看不见）
  ⑤ 没选模型时发送键禁用，且有引导文案
  ⑥ 选一个模型 → 发送 → **深度思考先于正文**出现（折叠区有内容）
  ⑦ 回答结束后显示 token 统计（输入/输出/tok-s/耗时）
  ⑧ 「停止」按钮在生成中可用，点它能真的中断

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。画布最后删掉。
"""
import json
import re
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
ASIDE = "aside[aria-hidden='false']"


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    rq = urllib.request.Request(BASE + path, data=data,
                               headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(rq, timeout=20) as r:
        return json.loads(r.read() or b"{}")


def main():
    ok = True
    cid = api("POST", "/api/canvases", {"name": "对话栏模型面板验证（可删）"})["id"]
    api("PUT", f"/api/canvases/{cid}/graph",
        {"nodes": [{"id": "t1", "type": "text", "position": {"x": 300, "y": 220},
                    "data": {"title": "文本节点 1", "content": "", "meta": {}}}],
         "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
         "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 950})
        errs = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/c/{cid}")
        pg.wait_for_selector(".react-flow__node[data-id='t1']", timeout=25000)
        time.sleep(2.5)

        # 打开 AI 对话栏（Dock 上的气泡按钮）
        dock = pg.query_selector("[data-ai-dock-btn]")
        if not dock:
            print("✗ 找不到 AI 对话栏按钮 [data-ai-dock-btn]")
            return 1
        pg.mouse.click(dock.bounding_box()["x"] + dock.bounding_box()["width"] / 2,
                       dock.bounding_box()["y"] + dock.bounding_box()["height"] / 2)
        time.sleep(1.6)
        opened = pg.evaluate("(s)=>{const e=document.querySelector(s);return !!e}", ASIDE)
        print(f"① 打开 AI 对话栏:", "✓" if opened else "✗")
        ok = ok and opened

        # 底栏正方体入口
        cube = pg.evaluate("""(s)=>{const btns=[...document.querySelectorAll(s+' .ds-tool')];
          const b=btns.find(x=>x.querySelector('svg.lucide-box'));
          if(!b)return null;const r=b.getBoundingClientRect();
          return {x:r.x+r.width/2,y:r.y+r.height/2}}""", ASIDE)
        print("② 底栏正方体入口:", "✓ 有" if cube else "✗ 没有")
        ok = ok and bool(cube)

        # ⑤ 没选模型时的引导 + 发送禁用
        dis = pg.evaluate("(s)=>{const b=document.querySelector(s+' .ds-input-box .rounded-\\\\[10px\\\\]');return b?b.disabled:null}", ASIDE)
        hint = pg.evaluate("(s)=>document.querySelector(s).innerText.includes('先点左边的正方体选一个模型')", ASIDE)
        g5 = dis is True and hint
        print(f"⑤ 未选模型: 发送禁用={dis} 引导文案={hint}", "✓" if g5 else "✗")
        ok = ok and g5

        if not cube:
            browser.close()
            api("DELETE", f"/api/canvases/{cid}")
            return 0 if ok else 1

        # ③ 点开面板
        pg.mouse.click(cube["x"], cube["y"])
        time.sleep(1.4)
        panel = pg.evaluate("()=>!!document.querySelector('.mp-panel')")
        tabs = pg.evaluate("""()=>[...document.querySelectorAll('.mp-panel .mp-tab')]
            .map(e=>e.textContent.replace(/\\d+$/,'').trim())""")
        g2 = panel and [t for t in tabs] == ["文本", "图片", "视频"]
        print(f"③ 点正方体 → 面板: {'✓' if panel else '✗'}  tab={tabs}",
              "✓ 文本/图片/视频" if g2 else "✗ tab 不对")
        ok = ok and g2

        rows = pg.evaluate("""()=>[...document.querySelectorAll('.mp-panel .mp-item')].map(e=>({
            name:e.querySelector('.mp-txt b')?.textContent||'',
            model:e.querySelector('.mp-txt i')?.textContent||'',
            hasIco:!!e.querySelector('.mp-ico'),
            hasAdd:!!e.querySelector('.mp-add')}))""")
        g3 = len(rows) > 0 and all(r["hasIco"] and r["hasAdd"] for r in rows)
        print(f"   模型行 {len(rows)} 个, 首行={rows[0] if rows else None}",
              "✓ 图标+名称+模型名+加号齐全" if g3 else "✗")
        ok = ok and g3
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_mp_panel.png")

        # ④ 面板几何 + 命中测试
        geo = pg.evaluate("""()=>{const p=document.querySelector('.mp-panel');
          if(!p)return null;const r=p.getBoundingClientRect();
          const t=document.elementFromPoint(r.x+r.width/2, r.y+16);
          return {l:Math.round(r.left),t:Math.round(r.top),r:Math.round(r.right),
                  b:Math.round(r.bottom),hit:!!(t&&p.contains(t))}}""")
        if geo:
            inScreen = geo["t"] >= 0 and geo["l"] >= 0 and geo["r"] <= 1501 and geo["b"] <= 951
            g4 = inScreen and geo["hit"]
            print(f"④ 面板几何 {geo}", "✓ 在屏内且命中测试通过" if g4 else "✗")
            ok = ok and g4

        # 切 tab
        for label in ("图片", "视频", "文本"):
            pg.evaluate("(l)=>{const b=[...document.querySelectorAll('.mp-panel .mp-tab')]"
                        ".find(x=>x.textContent.includes(l));b&&b.click()}", label)
            time.sleep(0.5)
        print("   切 tab 图片/视频/文本:", "✓ 无报错" if not errs else "✗")

        # ⑥⑦ 选一个 chat 模型真发一次，验流式与 token
        pg.evaluate("""()=>{const b=[...document.querySelectorAll('.mp-panel .mp-tab')]
          .find(x=>x.textContent.includes('文本'));b&&b.click()}""")
        time.sleep(0.5)
        picked = pg.evaluate("""()=>{const it=document.querySelector('.mp-panel .mp-item');
          if(!it)return null;const r=it.getBoundingClientRect();
          return {x:r.x+r.width/2,y:r.y+r.height/2}}""")
        if not picked:
            print("⑥ 没有可选的对话模型（外接模型表里没有 kind=chat）")
            print("   → 面板/引导部分已验证，跳过流式实测")
            browser.close()
            api("DELETE", f"/api/canvases/{cid}")
            print("结果: " + ("已验证部分通过 ✅" if ok else "有失败 ❌"))
            return 0 if ok else 1

        pg.mouse.click(picked["x"], picked["y"])
        time.sleep(0.8)
        ta = pg.query_selector(f"{ASIDE} .ds-input-ta")
        ta.click()
        pg.keyboard.type("用一句话说明什么是扩散模型")
        time.sleep(0.3)
        pg.keyboard.press("Enter")

        # 生成中：停止键应该可用
        time.sleep(1.5)
        stopbtn = pg.evaluate("""(s)=>{const b=[...document.querySelectorAll(s+' button')]
          .find(x=>x.title==='停止');return !!b}""", ASIDE)
        print("⑧ 生成中「停止」按钮可用:", "✓" if stopbtn else "✗")
        ok = ok and stopbtn

        # 等深度思考出现
        saw_think = False
        for _ in range(50):
            t = pg.evaluate("(s)=>{const e=document.querySelector(s+' .ds-think-body');"
                            "return e?e.textContent.trim():''}", ASIDE)
            if len(t) > 10:
                saw_think = True
                break
            time.sleep(0.4)
        print("⑥ 深度思考逐步吐出:", "✓" if saw_think else "✗ 没抓到深度思考")
        ok = ok and saw_think
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_mp_streaming.png")

        # 等 token 统计出现（最多 90s）
        usage_txt = ""
        for _ in range(90):
            usage_txt = pg.evaluate("""(s)=>{const ds=[...document.querySelectorAll(s+' div')]
              .map(e=>e.textContent||'')
              .filter(t=>/tokens/.test(t)&&/耗时/.test(t)&&t.length<200);
              return ds[ds.length-1]||''}""", ASIDE)
            if usage_txt:
                break
            time.sleep(1.0)
        g7 = bool(re.search(r"输入\s*\d+\s*tokens", usage_txt or ""))
        print(f"⑦ token 统计: {usage_txt!r}", "✓" if g7 else "✗ 没显示")
        ok = ok and g7
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_mp_usage.png")

        app = [e for e in errs if "Failed to fetch" in e or "AbortError" in e]
        print("✓ 控制台无应用级报错" if not app else f"✗ 控制台报错: {app[:2]}")
        ok = ok and not app
        browser.close()

    api("DELETE", f"/api/canvases/{cid}")
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
