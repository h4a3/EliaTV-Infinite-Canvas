# -*- coding: utf-8 -*-
"""实测：图片节点「生成中 X%」浮层在任务 **done** 后是否消失。

⚠️ 为什么用 route mock 而不是真生图：
   实测发现两个豆包账号今天的额度都用完了（quota_limit=3，quota_used 4/3，
   quota_remaining=0），真发请求只会秒失败，走不到 done 分支。
   本脚本只 mock **轮询这一个端点**（GET /api/tasks/<id>），
   提交用的还是真实接口（拿真实 task_id），其余链路全是真实的。
   这样验的正是本次要修的那段代码：done → applyGenerated → setGenBusy(false)。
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
if not imgs:
    print("没有图片素材")
    raise SystemExit(0)

cid = api("POST", "/api/canvases", {"name": "done浮层验证（可删）"})["id"]
api("PUT", f"/api/canvases/{cid}/graph", {
    "nodes": [{"id": "if1", "type": "image", "position": {"x": 320, "y": 220},
               "data": {"title": "图片节点", "content": "古风女子", "fileId": imgs[0]["id"],
                        "meta": {}, "width": 520, "height": 340}}],
    "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
    "deletedNodeIds": [], "deletedEdgeIds": [], "baseRevision": 0})

N = ".react-flow__node[data-id='if1']"

# 只拦「轮询单个任务」这一个 GET；提交 POST 不拦，走真实后端拿真 task_id。
MOCK_JS = """
() => {
  let n = 0;
  window.__ovMock = { done: false, hits: [], posts: [] };
  const real = window.fetch;
  // 单个任务的轮询：/api/tasks/<id>（不带 query）。
  // 列表接口是 /api/tasks?canvas_id=...，带 query，用 '?' 排除掉。
  const re = /\\/api\\/tasks\\/[0-9a-zA-Z_-]+$/;
  window.fetch = async (input, init) => {
    const url = typeof input === 'string' ? input
              : (input && input.url) ? input.url : String(input);
    const path = url.split('?')[0];
    if (re.test(path)) {
      window.__ovMock.hits.push(url);
      if (!window.__ovMock.done && ++n >= 3) {
        window.__ovMock.done = true;
        return new Response(JSON.stringify({
          status: 'done',
          result: { file_id: window.__mockFileId },
          created_at: new Date().toISOString(),
        }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      return new Response(JSON.stringify({
        status: 'running', result: { progress: '模型正在绘制…' },
        created_at: new Date().toISOString(),
      }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    // 提交生图任务的 POST：把真实响应体记下来，用于判断提交是否成功
    if (init && (init.method || '').toUpperCase() === 'POST'
        && /\\/api\\/generate/.test(path)) {
      const res = await real(input, init);
      const clone = res.clone();
      let body = '';
      try { body = await clone.text(); } catch (e) { body = '<unreadable>'; }
      window.__ovMock.posts.push({ url: path, status: res.status, body: body.slice(0, 300) });
      return res;
    }
    return real(input, init);
  };
}
"""

JS = """s => {
  const n = document.querySelector(s);
  const t = n ? n.innerText : '';
  return {
    gen: t.includes('生成中'),
    ok: t.includes('图片已生成'),
    img: n ? !!n.querySelector('img') : false,
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1500, "height": 1000})
    pg.on("console", lambda m: print("  [browser]", m.text[:160]) if m.type == "error" else None)

    pg.goto(f"{BASE}/index.html?v={int(time.time())}")
    time.sleep(0.4)
    pg.goto(f"{BASE}/#/c/{cid}")
    pg.wait_for_selector(N + " .canvas-node", state="attached", timeout=25000)
    time.sleep(2.6)

    # 装 mock：轮询到第 3 次就返回 done
    pg.evaluate("f=>{window.__mockFileId=f}", imgs[0]["id"])
    pg.evaluate(MOCK_JS, "__HOOK__")

    bb = pg.evaluate(
        "s=>{const e=document.querySelector(s+' .canvas-node');"
        "const r=e.getBoundingClientRect();return{x:r.x+r.width/2,y:r.y+r.height*0.3}}", N)
    pg.mouse.click(bb["x"], bb["y"])
    time.sleep(1.4)

    send = pg.evaluate(
        "s=>{const t=document.querySelector(s+' .composer-send');if(!t)return null;"
        "const r=t.getBoundingClientRect();return{x:r.x+r.width/2,y:r.y+r.height/2}}", N)
    print("发送键存在:", bool(send))
    if not send:
        pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_ov_done.png")
        b.close()
        api("DELETE", f"/api/canvases/{cid}")
        raise SystemExit(0)

    # 提交前把 mock 装到真实 task_id 上：先监听提交请求拿 task_id
    pg.mouse.click(send["x"], send["y"])
    print("\n秒 | 生成中 | 图片已生成 | mock命中")
    seen_running = False
    result = "UNKNOWN"
    for i in range(40):
        time.sleep(0.5)
        st = pg.evaluate(JS, N)
        hits = pg.evaluate("() => (window.__ovMock ? window.__ovMock.hits.length : 0)")
        done = pg.evaluate("() => (window.__ovMock ? window.__ovMock.done : false)")
        print(f"  {i*0.5:4.1f} |  {str(st['gen']):5} | {str(st['ok']):5} | {hits}")
        if st["gen"]:
            seen_running = True
        if done and not st["gen"]:
            result = "PASS 生成中浮层在 done 后消失"
            break
        if done and st["gen"]:
            result = "FAIL 拿到 done 后浮层仍在（用户报的卡死）"
            break
    else:
        result = "TIMEOUT 20s 内未拿到 done"

    print("\n是否见过『生成中』:", seen_running)
    print("结论:", result)
    pg.screenshot(path="E:/EliaTV-Infinite-Canvas/tests/_ov_done.png")
    b.close()

api("DELETE", f"/api/canvases/{cid}")
print("已清理")
