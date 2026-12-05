# -*- coding: utf-8 -*-
"""验证「设置 → 外接模型」里的一键测速（用户 22:0x 追加的需求）。

断言：
  ① 每个模型行有「测连通」和「测速」两颗按钮（别把两个搞混）
  ② 供应商标题栏有「一键测速」按钮
  ③ 点「一键测速」→ 并发测完该供应商下的对话模型，列表出现速度数字
  ④ 测过的模型行**就地**显示「首字 x.xs · N tok/s」（不用切页面看）
  ⑤ 列表按速度从快到慢重排（最快的排第一）
  ⑥ 测速结果落到后端后，AI 对话栏的模型面板能读到（speed 字段非 null）

用 E:\\EliaTV-Infinite-Canvas\\.venv\\Scripts\\python.exe 跑。
⚠️ 测速会真的调模型（消耗一点额度），所以只测一个供应商、且**必须用临时环境**：
   本脚本不创建/删除画布，只在设置页上操作，跑完把测速记录清掉。
"""
import json
import re
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    rq = urllib.request.Request(BASE + path, data=data,
                               headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(rq, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def clear_speeds():
    """跑完清掉测速记录，别在用户库里留垃圾。"""
    try:
        import os
        p = "E:/EliaTV-Infinite-Canvas/data/model_speed.json"
        if os.path.exists(p):
            os.remove(p)
            return "已清"
    except Exception as e:
        return f"清理失败 {e}"
    return "无记录"


def main():
    ok = True
    # 找一个有对话模型的供应商
    models = api("GET", "/api/custom-models")["models"]
    chats = [m for m in models if m.get("kind") == "chat"]
    if not chats:
        print("没有 kind=chat 的外接模型，无法测速验证")
        return 1
    base = chats[0].get("base_url") or ""
    print(f"测试供应商: {base}（{len(chats)} 个对话模型）")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1500, "height": 1000})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"{BASE}/#/")
        time.sleep(2.0)

        # 打开设置弹窗。它默认就落在「模型与账号」tab（外接模型区就在那里面）。
        opened = False
        for sel in ("[title^='设置']", "button:has-text('设置')"):
            el = pg.query_selector(sel)
            if el:
                el.click(); opened = True; break
        if not opened:
            print("✗ 找不到设置入口")
            browser.close()
            return 1
        time.sleep(2.0)
        # 确认外接模型区真的在（默认 tab 应该是它）
        has_cm = pg.evaluate("()=>!!document.querySelector('.space-y-2')")
        print("   外接模型区已渲染:", "✓" if has_cm else "✗")

        # ① 行内两颗按钮
        btns = pg.evaluate("""()=>[...document.querySelectorAll('button')].map(b=>b.textContent.trim())""")
        n_lian = sum(1 for b in btns if b == "测连通")
        n_su = sum(1 for b in btns if b == "测速")
        g1 = n_lian >= 1 and n_su >= 1
        print(f"① 行内按钮: 测连通={n_lian} 测速={n_su}", "✓" if g1 else "✗")
        ok = ok and g1

        # ② 一键测速按钮
        has_all = pg.evaluate("()=>[...document.querySelectorAll('button')].some(b=>b.textContent.trim()==='一键测速')")
        print("② 供应商标题栏「一键测速」:", "✓ 有" if has_all else "✗ 没有")
        ok = ok and has_all

        if not has_all:
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_speedall_missing.png")
            browser.close()
            print("结果: " + ("部分通过 ✅" if ok else "有失败 ❌"))
            return 0 if ok else 1

        # ③ 点一键测速，等结果
        #    ⚠️ 必须先在左侧列表里**选中目标供应商** —— 详情区只渲染当前选中的那一个，
        #    刚打开时选中的是列表第一个（可能是 DeepSeek 而不是我们要测的那家）。
        picked = pg.evaluate("""(want)=>{
          const rows=[...document.querySelectorAll('button,div')].filter(e=>
            (e.textContent||'').trim().length<60 && (e.textContent||'').includes('agnes'));
          const el=rows[rows.length-1]||rows[0];
          if(!el)return false;
          el.click(); return true;}""", base)
        time.sleep(1.2)
        print(f"   选中目标供应商: {'✓' if picked else '✗'}")
        ok = ok and picked

        t0 = time.time()
        pg.evaluate("()=>{const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='一键测速');b&&b.click()}")
        # 等「测速完成」文案。实测 10 个模型约 7s，这里留 150s 余量
        #（⚠️ 之前只等 1 秒就断言 → 拿到的是「正在测」的中间文案，误判成失败）
        done = ""
        for _ in range(150):
            done = pg.evaluate("()=>{const e=document.querySelectorAll('p');for(const x of e){const t=x.textContent||'';if(/测速完成|都调不通|一键测速失败/.test(t))return t}return ''}")
            if done:
                break
            time.sleep(1.0)
        print(f"③ 一键测速耗时 {time.time()-t0:.1f}s")
        print(f"   结果文案: {done[:170]}")
        g3 = "测速完成" in done
        print("  ", "✓ 并发测完并给出排名" if g3 else "✗ 没拿到结果")
        ok = ok and g3
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_speedall_done.png")

        # ④⑤ 列表里出现速度、且按速度排序
        rows = pg.evaluate("""()=>[...document.querySelectorAll('.space-y-2 > div')].map(r=>{
          const name=(r.querySelector('.text-\\\\[12\\\\.5px\\\\]')||{}).textContent||'';
          const sub=(r.querySelector('.text-\\\\[10\\\\.5px\\\\]')||{}).textContent||'';
          return {name:name.trim(), sub:sub.trim()};})""")
        withSpeed = [r for r in rows if "tok/s" in r["sub"]]
        g4 = len(withSpeed) >= 1
        print(f"④ 行内就地显示速度: {len(withSpeed)}/{len(rows)} 行",
              "✓" if g4 else "✗")
        ok = ok and g4

        # 解析速度值，检查是不是降序
        vals = []
        for r in withSpeed:
            m = re.search(r"([\d.]+)\s*tok/s", r["sub"])
            if m:
                vals.append((r["name"], float(m.group(1))))
        desc = all(vals[i][1] >= vals[i + 1][1] - 0.01 for i in range(len(vals) - 1))
        print(f"⑤ 按速度降序: {vals[:4]} →", "✓" if desc else "✗ 顺序不对")
        ok = ok and desc

        print("✓ 控制台无报错" if not errs else f"✗ 控制台报错: {errs[:2]}")
        ok = ok and not errs
        browser.close()

    # ⑥ 后端落库 + 模型面板能读到
    speeds = {}
    try:
        with open("E:/EliaTV-Infinite-Canvas/data/model_speed.json", encoding="utf-8") as f:
            speeds = json.load(f)
    except Exception:
        pass
    d = api("GET", "/api/chat/models")
    got = [x for x in d["chat"] if x.get("speed")]
    print(f"⑥ 落盘 {len(speeds)} 条 / 模型面板能读到 {len(got)} 个 speed",
          "✓" if got else "✗")
    ok = ok and bool(got)

    print(clear_speeds())
    print("结果: " + ("全部通过 ✅" if ok else "有失败 ❌"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
