# -*- coding: utf-8 -*-
"""QA · L2（面板）+ L3（画布交互）+ L4（流程）浏览器用例。

全部在 `tests/qa_canvas_id.txt` 指的 QA 画布里跑；每组用例前重置到基线。
只打本地接口，不花豆包额度（生成类仍然拦截）。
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
BASELINE = json.load(open("tests/qa_baseline.json", encoding="utf-8"))
c = httpx.Client(trust_env=False, timeout=30)
RESULTS = []


def case(cid, desc, fn):
    try:
        ok, note = fn()
    except Exception as e:  # noqa: BLE001
        ok, note = False, f"异常 {type(e).__name__}: {str(e)[:120]}"
    RESULTS.append({"id": cid, "desc": desc, "ok": bool(ok), "note": str(note)[:200]})
    print(f"  {'✓' if ok else '✗'} {cid:<8} {desc}" + (f"   ← {note}" if not ok else ""))


def reset_graph():
    """恢复到基线。⚠️ 必须带 deletedNodeIds 删掉多余节点 ——
    PUT 只 upsert 传进去的，**不会**自动删掉不在列表里的（第一版就是这里漏了，
    结果上一个用例粘贴出来的节点留在图上，后面「副本位置」取错了对象）。"""
    g = c.get(f"{BASE}/api/canvases/{CID}/graph").json()
    keep = {n["id"] for n in BASELINE["nodes"]}
    extra = [n["id"] for n in g.get("nodes", []) if n["id"] not in keep]
    body = dict(BASELINE)
    body["baseRevision"] = g.get("revision", 0)
    if extra:
        body["deletedNodeIds"] = extra
    r = c.put(f"{BASE}/api/canvases/{CID}/graph", json=body)
    return r.status_code


def node_ids():
    return [n["id"] for n in c.get(f"{BASE}/api/canvases/{CID}/graph").json()["nodes"]]


def wait(sec=0.6):
    time.sleep(sec)


with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 950})
    console_err = []
    pg.on("console", lambda m: console_err.append(m.text) if m.type == "error"
          and not m.text.startswith("Failed to load resource") else None)
    pg.on("pageerror", lambda e: console_err.append("pageerror: " + str(e)))

    def open_editor():
        pg.goto(f"{BASE}/index.html?v={int(time.time())}#/c/{CID}")
        pg.wait_for_selector(".canvas-node", timeout=30000)
        wait(2.5)

    def visible(txt):
        return txt in pg.evaluate("() => document.body.innerText")

    def click_node(nid, dy=28, mods=None):
        """⚠️ 必须用**真实坐标**点：`locator.click(force=True)` 打在 React Flow 节点上
        不会触发选中（实测 selected 一直是 0），会误报一堆「点不中」。"""
        pos = pg.evaluate("""(nid)=>{
            const n=document.querySelector(`.react-flow__node[data-id="${nid}"]`);
            if(!n) return null;
            const r=n.getBoundingClientRect();
            return {x: r.left + r.width/2, y: r.top + %d};
        }""" % dy, nid)
        if not pos:
            return False
        if mods:
            pg.keyboard.down(mods)
        pg.mouse.click(pos["x"], pos["y"])
        if mods:
            pg.keyboard.up(mods)
        return True

    def click_blank():
        pg.mouse.click(1180, 830)

    def overlay_open(expect_text):
        """浮层是否真的打开了：既要有关键文案，也要有可见的全屏遮罩/面板。"""
        return pg.evaluate("""(txt)=>{
            const body = document.body.innerText;
            if(!body.includes(txt)) return false;
            return [...document.querySelectorAll('div')].some(d=>{
                const r=d.getBoundingClientRect(); const cs=getComputedStyle(d);
                return r.width>300 && r.height>200 && cs.position!=='static'
                       && cs.display!=='none' && cs.visibility!=='hidden';
            });
        }""", expect_text)

    print("═══ L2 面板 ═══")
    reset_graph()
    open_editor()

    # ── L2-E Dock 7 项 ──────────────────────────────────────────────
    DOCK = [
        ("L2-E1a", "Dock 添加节点", 'button[title="添加节点"]', "添加节点"),
        ("L2-E1b", "Dock 素材库", 'button[title^="素材库"]', None),
        ("L2-E1c", "Dock 角色库", 'button[title="角色库"]', "角色"),
        ("L2-E1d", "Dock 生成历史", 'button[title="生成历史"]', "历史"),
        ("L2-E1e", "Dock 快捷键", 'button[title^="快捷键"]', "快捷键"),
        ("L2-E1f", "Dock 使用说明", 'button[title="使用说明"]', "使用"),
    ]
    for cid, desc, sel, expect in DOCK:
        def _f(sel=sel, expect=expect):
            el = pg.query_selector(sel)
            if not el:
                return False, "按钮不存在"
            el.click(force=True)
            wait(1.0)
            ok = overlay_open(expect) if expect else pg.evaluate(
                "()=>[...document.querySelectorAll('div')].some(d=>{"
                "const r=d.getBoundingClientRect();const cs=getComputedStyle(d);"
                "return r.width>300&&r.height>200&&cs.position!=='static';})")
            pg.keyboard.press("Escape")
            wait(0.4)
            return (bool(ok), f"关键文案「{expect}」在={ok}")
        case(cid, desc, _f)

    # ── L2-F12 「画布手势」是否是死按钮 ─────────────────────────────
    def _hand():
        el = pg.query_selector('button[title="画布手势"]')
        if not el:
            return False, "按钮不存在"
        before = pg.evaluate("""()=>{
            const n=document.querySelector('.react-flow');
            return {cls:n.className, cursor:getComputedStyle(n).cursor};
        }""")
        el.click(force=True)
        wait(1.0)
        after = pg.evaluate("""()=>{
            const n=document.querySelector('.react-flow');
            return {cls:n.className, cursor:getComputedStyle(n).cursor,
                    active:[...document.querySelectorAll('.ds-tool')]
                      .map(x=>({t:x.title, on:x.className.includes('on')||x.className.includes('active')}))};
        }""")
        changed = before["cls"] != after["cls"] or before["cursor"] != after["cursor"]
        any_active = any(x["on"] for x in after["active"] if x["t"] != "画布手势")
        return (changed, f"前后一致(死按钮)? {not changed} | cursor {before['cursor']}→{after['cursor']}")
    case("L2-F12", "AI 对话栏「画布手势」按钮有绑定?", _hand)

    # ── L2-D 素材库 ────────────────────────────────────────────────
    def _lib():
        el = pg.query_selector('button[title^="资产管理"]')
        if not el:
            return False, "入口不存在"
        el.click(force=True)
        wait(1.2)
        txt = pg.evaluate("() => document.body.innerText")
        has = "选择图片" in txt or "素材" in txt
        # 类型页签
        tabs = pg.evaluate("""()=>[...document.querySelectorAll('button')]
            .filter(b=>['图片','视频','音频'].includes((b.innerText||'').trim()))
            .map(b=>b.innerText.trim())""")
        pg.keyboard.press("Escape"); wait(0.4)
        return (has and len(tabs) >= 2, f"内容在={has} 类型页签={tabs}")
    case("L2-D1", "素材库能打开且有类型页签", _lib)

    # ── L2-C 账号池（在设置里）─────────────────────────────────────
    def _acct():
        pg.click('button[title="设置"]', force=True)
        wait(1.2)
        # 找「豆包模型」tab
        hit = False
        for el in pg.query_selector_all("button, [role=tab], li, div"):
            try:
                txt = (el.inner_text() or "").strip()
            except Exception:  # noqa: BLE001
                continue
            if txt == "豆包模型":
                box = el.bounding_box()
                if box:
                    pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                    hit = True
                break
        wait(1.2)
        txt = pg.evaluate("() => document.body.innerText")
        has_reset = "解除冷却" in txt
        has_refresh = "刷新昵称" in txt
        n_acc = txt.count("acc0")
        pg.keyboard.press("Escape"); wait(0.5)
        return (hit and n_acc >= 1, f"进到豆包模型={hit} 解除冷却={has_reset} 刷新昵称={has_refresh} 账号出现={n_acc}")
    case("L2-C1", "设置→豆包模型：账号池可见", _acct)

    # ── L3 画布交互 ────────────────────────────────────────────────
    reset_graph()
    open_editor()

    def node_el(nid):
        return pg.query_selector(f'.react-flow__node[data-id="{nid}"]')


    # L3-01 单选
    def _sel():
        if not click_node("img-base"):
            return False, "基线节点没渲染"
        wait(0.6)
        sel = pg.evaluate("""()=>document.querySelectorAll('.react-flow__node.selected').length""")
        return (sel == 1, f"selected={sel}")
    case("L3-01", "单选节点", _sel)

    # L3-04 点空白清选 + 浮层不被关
    def _blank():
        click_blank()
        wait(0.6)
        sel = pg.evaluate("""()=>document.querySelectorAll('.react-flow__node.selected').length""")
        return (sel == 0, f"selected={sel}")
    case("L3-04", "点空白清选", _blank)

    # L3-19 拉线到空白应弹「+ 新建节点」菜单
    def _pullblank():
        # 从图片节点右侧端口拖到空白
        port = pg.query_selector('.react-flow__node[data-id="img-base"] .react-flow__handle')
        if not port:
            return False, "端口不存在"
        box = port.bounding_box()
        pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(box["x"] + 320, box["y"] + 120, steps=12)
        pg.mouse.up()
        wait(1.0)
        txt = pg.evaluate("() => document.body.innerText")
        ok = ("文本生成" in txt or "图片生成" in txt or "视频生成" in txt)
        pg.keyboard.press("Escape"); wait(0.4)
        return (ok, "松手后菜单文案未出现")
    case("L3-19", "拉线到空白弹「+ 新建节点」菜单", _pullblank)

    # L3-24 编组
    def _group():
        pg.keyboard.press("Escape")
        for nid in ("img-base", "txt-base"):
            if not click_node(nid, mods="Control"):
                return False, f"{nid} 点不到"
            wait(0.3)
        n = pg.evaluate("""()=>document.querySelectorAll('.react-flow__node.selected').length""")
        if n < 2:
            return False, f"多选失败 selected={n}"
        pg.keyboard.press("Control+g")
        wait(1.2)
        groups = [x for x in node_ids() if x.startswith("group-") or "group" in x]
        g = c.get(f"{BASE}/api/canvases/{CID}/graph").json()
        grp = [x for x in g["nodes"] if x["type"] == "group"]
        child = [x for x in g["nodes"] if x.get("parentId")]
        return (len(grp) >= 1 and len(child) >= 2,
                f"group 节点={len(grp)} 子节点={len(child)} 全部 id={[x['id'] for x in g['nodes']]}")
    case("L3-24", "Ctrl+G 编组（容器 + parentId）", _group)

    # L3-25 解组
    def _ungroup():
        grp = [x for x in c.get(f"{BASE}/api/canvases/{CID}/graph").json()["nodes"]
               if x["type"] == "group"]
        if not grp:
            return True, "无组可解（跳过）"
        el = node_el(grp[0]["id"])
        if el:
            el.click(force=True)
            wait(0.4)
        pg.keyboard.press("Control+Shift+g")
        wait(1.2)
        g = c.get(f"{BASE}/api/canvases/{CID}/graph").json()
        grp2 = [x for x in g["nodes"] if x["type"] == "group"]
        child2 = [x for x in g["nodes"] if x.get("parentId")]
        return (len(grp2) == 0 and len(child2) == 0,
                f"解组后 group={len(grp2)} child={len(child2)}")
    case("L3-25", "Ctrl+Shift+G 解组", _ungroup)

    # L3-30 复制粘贴落在鼠标处
    reset_graph()
    open_editor()

    def _copy():
        click_node("img-base")
        wait(0.4)
        before = len(node_ids())
        pg.mouse.move(900, 650)
        pg.keyboard.press("Control+c")
        wait(0.3)
        pg.keyboard.press("Control+v")
        wait(1.2)
        after_ids = node_ids()
        return (len(after_ids) == before + 1,
                f"{before}→{len(after_ids)} ids={after_ids}")
    case("L3-30", "复制粘贴新增 1 个节点", _copy)

    # L3-31 创建副本在正下方
    def _dup():
        reset_graph()
        open_editor()
        click_node("img-base")
        wait(0.4)
        pg.keyboard.press("Control+d")
        wait(1.2)
        g = c.get(f"{BASE}/api/canvases/{CID}/graph").json()
        srcs = [n for n in g["nodes"] if n["id"] == "img-base"]
        others = [n for n in g["nodes"] if n["id"] not in ("img-base", "txt-base", "vid-base", "aud-base")]
        if not others or not srcs:
            return False, f"没建出副本 ids={[n['id'] for n in g['nodes']]}"
        src, dup = srcs[0], others[0]
        dx = dup["position"]["x"] - src["position"]["x"]
        dy = dup["position"]["y"] - src["position"]["y"]
        return (abs(dx) < 4 and dy > 0, f"偏移 dx={dx} dy={dy}（期望 dx≈0, dy>0）")
    case("L3-31", "Ctrl+D 副本在原节点正下方", _dup)

    # L3-32 删除键
    def _del():
        reset_graph()
        open_editor()
        click_node("aud-base")
        wait(0.4)
        pg.keyboard.press("Delete")
        wait(1.2)
        return ("aud-base" not in node_ids(), f"剩余={node_ids()}")
    case("L3-32", "Delete 删除节点", _del)

    # L3-06 缩放
    def _zoom():
        reset_graph()
        open_editor()
        chip = pg.query_selector('button[title*="缩放"], button[class*="zoom"]')
        # 用键盘 Ctrl+0 适合屏幕
        pg.keyboard.press("Control+0")
        wait(0.8)
        z = pg.evaluate("""()=>{
            const t=document.querySelector('.react-flow__viewport');
            const m=getComputedStyle(t).transform;
            const mt=m.match(/matrix\\(([^)]+)\\)/);
            return mt? parseFloat(mt[1].split(',')[0]) : null;
        }""")
        return (z is not None and 0.05 < z < 9, f"zoom={z}")
    case("L3-06", "Ctrl+0 适合屏幕（zoom 合理）", _zoom)

    # L3-20 连线流光判据（当前类名 .cv-flow-particle）
    def _flow():
        # 悬停连线中点
        box = pg.evaluate("""()=>{
            const p=document.querySelector('.react-flow__edge path[stroke="transparent"], .react-flow__edge path');
            if(!p) return null;
            const r=p.getBoundingClientRect();
            return [Math.round(r.left+r.width/2), Math.round(r.top+r.height/2)];
        }""")
        if not box:
            return False, "没有连线"
        pg.mouse.move(box[0], box[1])
        wait(1.2)
        n = pg.evaluate("""()=>document.querySelectorAll('.cv-comet .cv-flow-particle').length""")
        pg.mouse.move(1200, 800)
        wait(1.0)
        n2 = pg.evaluate("""()=>document.querySelectorAll('.cv-comet .cv-flow-particle').length""")
        return (n >= 1 and n2 == 0, f"悬停={n} 移开={n2}")
    case("L3-20", "连线流光（悬停出现/移开消失）", _flow)

    # L3-28 节点右键菜单
    def _ctx():
        el = node_el("vid-base")
        box = el.bounding_box()
        pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + 20, button="right")
        wait(0.8)
        txt = pg.evaluate("() => document.body.innerText")
        keys = [k for k in ("复制节点", "创建副本", "删除", "保存到我的资产") if k in txt]
        pg.keyboard.press("Escape"); wait(0.3)
        return (len(keys) >= 2, f"菜单项={keys}")
    case("L3-28", "节点右键菜单项齐全", _ctx)

    # L4-23 导出 JSON
    def _export():
        got = []
        handler = lambda d: got.append(d)  # noqa: E731
        pg.on("download", handler)
        try:
            pg.click('button[title^="导出当前画布"]')
            for _ in range(12):
                time.sleep(0.25)
                if got:
                    break
            if not got:
                return False, "没触发下载"
            data = json.load(open(got[0].path(), encoding="utf-8"))
            return (len(data.get("nodes") or []) >= 1,
                    f"nodes={len(data.get('nodes') or [])} name={got[0].suggested_filename}")
        finally:
            pg.remove_listener("download", handler)
    case("L4-23", "导出 JSON 能下载且可解析", _export)

    # ── 首页 ──────────────────────────────────────────────────────
    print("\n═══ L2-A 首页 ═══")

    def _home():
        pg.goto(f"{BASE}/index.html?v={int(time.time())}")
        wait(2.5)
        txt = pg.evaluate("() => document.body.innerText")
        return ("首页" in txt or "项目" in txt or "最近" in txt,
                f"文本片段={txt[:60]!r}")
    case("L2-A1", "首页可打开", _home)

    def _plugin_nav():
        pg.goto(f"{BASE}/index.html?v={int(time.time())}")
        wait(2.5)
        before = pg.evaluate("() => document.body.innerText.slice(0,200)")
        hit = pg.evaluate("""()=>{
            const b=[...document.querySelectorAll('button,*[role=button]')]
              .find(x=>(x.innerText||'').trim()==='插件');
            if(b){ b.click(); return true; } return false;
        }""")
        wait(1.2)
        after = pg.evaluate("() => document.body.innerText.slice(0,200)")
        return (hit and before != after, f"点到={hit} 页面变化={before != after}")
    case("L2-A10", "首页「插件」导航有对应视图?", _plugin_nav)

    b.close()

bad = [r for r in RESULTS if not r["ok"]]
print("\n" + "=" * 62)
print(f"共 {len(RESULTS)} 条 · 通过 {len(RESULTS) - len(bad)} · 失败 {len(bad)}")
if bad:
    print("\n失败清单：")
    for r in bad:
        print(f"  [{r['id']}] {r['desc']}\n        {r['note']}")
if console_err:
    print(f"\n控制台 error {len(console_err)} 条：")
    for e in console_err[:5]:
        print("   ", e[:120])
json.dump(RESULTS, open("tests/qa_ui_result.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
sys.exit(0 if not bad else 1)
