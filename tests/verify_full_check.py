# -*- coding: utf-8 -*-
"""新画布全功能实测（用户 2026-10-18：「新建一个画布测试」）。

按用户在真实使用路径逐项过一遍：
  ① 画布加载 → 三个节点都在
  ② 左下角工具栏：资产管理 / 连线 / 整理 / 小地图 / 网格吸附 / 缩放
  ③ 缩放菜单展开（百分比输入 + 放大/缩小/适合屏幕 + 三档预设）
  ④ 网格吸附开关（默认开 → 关 → 再开）
  ⑤ 小地图展开位置（水平居中于按钮、底边贴按钮上沿 8px）
  ⑥ AI 对话栏：Skill 面板 / 加号菜单（图片附件）
  ⑦ 点击有数据的视频节点 → 只显示上方工具条，下方对话栏不出现
"""
import sys
import time

import httpx
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8100"
fails = []


def build_canvas(c):
    """⚠️⚠️ **自己建一个带 3 个节点的临时画布**（2026-10-25 修）。

    以前这个脚本写死了一个画布 id（`75bb7b1c7396`）——
    那个画布**早就被清空了**（nodes=[]，revision 都涨到 33），
    → 用例 ①「三个节点都渲染」永远是 0 个，而后面 ②~⑤ 却全过
    （工具栏/缩放/小地图跟画布内容无关）→ 看起来像"部分功能坏了"，其实是测试数据过期。

    ✅ 现在每次现建一个带 文本/图片/视频 三个节点的画布，跑完删掉。
       视频节点要**有真实文件**（有 fileId 才会渲染 <video>，用例 ⑦ 要找它）。"""
    vids = c.get(f"{BASE}/api/files?kind=video").json().get("files", [])
    imgs = c.get(f"{BASE}/api/files?kind=image").json().get("files", [])
    if not vids or not imgs:
        return None, None
    vid, img = vids[0]["id"], imgs[0]["id"]
    cid = c.post(f"{BASE}/api/canvases", json={"name": "全功能实测（可删）"}).json()["id"]
    c.put(f"{BASE}/api/canvases/{cid}/graph", json={
        "nodes": [
            {"id": "t1", "type": "text", "position": {"x": 120, "y": 140},
             "data": {"title": "文本节点 1", "content": "全功能实测用的文本", "meta": {}}},
            {"id": "i1", "type": "image", "position": {"x": 520, "y": 140},
             "data": {"title": "图片节点 1", "content": "", "fileId": img, "meta": {},
                      "width": 520, "height": 330}},
            {"id": "v1", "type": "video", "position": {"x": 520, "y": 560},
             "data": {"title": "视频节点 1", "content": "", "fileId": vid, "meta": {},
                      "width": 520, "height": 330}},
        ],
        "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})
    return cid, vid


def chk(n, ok, d=""):
    print(f"  {n} →", "✓" if ok else f"✗ {d}")
    if not ok:
        fails.append(n)


def main() -> int:
    c = httpx.Client(trust_env=False, timeout=60)
    try:
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1600, "height": 950}, device_scale_factor=2)
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
            CID, _vid = build_canvas(c)
            if not CID:
                print("✗ 素材库里没有可用的图片/视频 → 无法建测试画布")
                return 1
            pg.goto(f"{BASE}/index.html?v={int(time.time())}")
            pg.wait_for_timeout(500)
            pg.goto(f"{BASE}/#/c/{CID}")
            pg.wait_for_selector(".react-flow", timeout=30000)
            pg.wait_for_timeout(4500)

            # ① 节点
            n = pg.locator(".react-flow__node").count()
            chk("① 三个节点都渲染", n == 3, f"{n} 个")
            names = pg.evaluate("""()=>[...document.querySelectorAll('.react-flow__node')]
                .map(e=>e.innerText.split('\\n')[0])""")
            print("     节点:", names)

            # ② 工具栏
            bar = pg.evaluate("""()=>[...document.querySelectorAll(
                '.absolute.bottom-3.left-3 > *')].map(b=>(b.title||b.innerText||'').trim().slice(0,10))""")
            print("     工具栏:", bar)
            chk("② 工具栏含资产管理/整理/小地图/吸附/缩放",
                any('资产管理' in x for x in bar) and any('小地图' in x for x in bar)
                and any('网格吸附' in x for x in bar) and any('缩放' in x for x in bar), str(bar))

            # ③ 缩放菜单
            zb = pg.locator("[title*='缩放（点击展开菜单）']").first
            zb.click(); pg.wait_for_timeout(1000)
            rows = pg.evaluate("""()=>[...document.querySelectorAll('.zm-row')]
                .map(r=>r.innerText.replace(/\\n+/g,' '))""")
            print("     缩放菜单:", rows)
            chk("③ 缩放菜单 6 项", len(rows) == 6, str(rows))
            chk("③ 有百分比输入框", pg.locator(".zm-input").count() == 1)
            pg.keyboard.press("Escape"); pg.wait_for_timeout(500)

            # ④ 网格吸附
            sb = pg.locator("button[title*='网格吸附']").first
            t1 = sb.get_attribute("title")
            sb.click(); pg.wait_for_timeout(600)
            t2 = sb.get_attribute("title")
            sb.click(); pg.wait_for_timeout(600)
            t3 = sb.get_attribute("title")
            chk("④ 网格吸附 默认开→关→开",
                '已开启' in t1 and '已关闭' in t2 and '已开启' in t3, f"{t1} / {t2} / {t3}")

            # ⑤ 小地图
            mb = pg.locator("[title*='显示 / 隐藏小地图']").first
            mb.click(); pg.wait_for_timeout(1500)
            m = pg.evaluate("""()=>{
              const el=document.querySelector('.react-flow__minimap');
              const btn=[...document.querySelectorAll('button')].find(b=>(b.title||'').includes('小地图'));
              if(!el||!btn) return null;
              const r=el.getBoundingClientRect(),k=btn.getBoundingClientRect();
              return {dcx:Math.round(Math.abs((r.x+r.width/2)-(k.x+k.width/2))),
                      gapY:Math.round(k.y-r.bottom)};}""")
            print("     小地图:", m)
            chk("⑤ 小地图位置正确", bool(m) and m["dcx"] <= 2 and 4 <= m["gapY"] <= 14, str(m))
            mb.click(); pg.wait_for_timeout(500)

            # ⑥ AI 对话栏
            pg.locator("[title='打开 AI 对话栏']").first.click()
            pg.wait_for_timeout(1500)
            # ⚠️ 对话栏输入框现在是 contentEditable div（.ds-ce[data-ph]），
            #    旧的 textarea[placeholder=…] 选择器匹配不到（2026-10-25 修）。
            chk("⑥ 对话栏打开", pg.locator(".ds-ce[data-ph*='开始你的创作']").count() > 0)
            # Skill 面板
            pg.locator("[title*='选择 Skill']").first.click(); pg.wait_for_timeout(1200)
            sk = pg.evaluate("""()=>[...document.querySelectorAll('.sk-item')]
                .map(x=>x.innerText.split('\\n')[0])""")
            chk("⑥ Skill 面板列出技能", len(sk) > 0, str(sk))
            print("     Skill:", sk)
            pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
            # 加号菜单
            pg.locator("[title='添加图片附件']").first.click(); pg.wait_for_timeout(1000)
            menu = pg.evaluate("""()=>[...document.querySelectorAll('.mp-item')]
                .map(x=>x.innerText.trim())""")
            chk("⑥ 加号菜单两项", len(menu) == 2, str(menu))
            print("     加号菜单:", menu)
            pg.keyboard.press("Escape"); pg.wait_for_timeout(400)

            # ⑦ 点有数据的视频节点 → 只显示上方工具条
            vp = pg.evaluate("""()=>{const el=[...document.querySelectorAll('.react-flow__node')]
                .find(n=>n.querySelector('video'));
              if(!el) return null; const r=el.getBoundingClientRect();
              return [Math.round(r.x+r.width/2), Math.round(r.y+r.height/2)];}""")
            if vp:
                pg.mouse.click(vp[0], vp[1]); pg.wait_for_timeout(1500)
                top_tool = pg.evaluate("""()=>{
                  const el=[...document.querySelectorAll('.react-flow__node')]
                    .find(n=>n.querySelector('video'));
                  return !!(el && el.querySelector('.img-toolbar'));}""")
                bottom = pg.evaluate("""()=>{
                  const el=[...document.querySelectorAll('.react-flow__node')]
                    .find(n=>n.querySelector('video'));
                  return !!(el && el.querySelector('.node-composer'));}""")
                chk("⑦ 有数据视频节点：显示上方工具条", top_tool)
                chk("⑦ 有数据视频节点：不显示下方对话栏", not bottom)
            else:
                chk("⑦ 找到视频节点", False)

            print("页面错误:", errs[:2])
            if errs:
                fails.append("页面报错")
            pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_full_check.png")
            b.close()
    finally:
        # 清理临时画布
        try:
            c.delete(f"{BASE}/api/canvases/{CID}")
        except Exception:  # noqa: BLE001
            pass
    print("\n" + ("✅ 全部通过" if not fails else "❌ 失败: " + "; ".join(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
