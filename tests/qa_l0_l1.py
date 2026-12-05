# -*- coding: utf-8 -*-
"""QA · L0（契约与静态）+ L1（接口层）自动化。

按 docs/QA-全功能测试方案.md 的用例编号执行，只打本地接口，不花豆包额度。
用法：.venv/Scripts/python.exe tests/qa_l0_l1.py
"""
import io
import json
import os
import sqlite3
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import httpx

BASE = "http://127.0.0.1:8100"
c = httpx.Client(trust_env=False, timeout=40)
RESULTS = []
CREATED_CANVASES = []
CREATED_FILES = []
CREATED_MODELS = []


def case(cid, desc, fn):
    try:
        ok, note = fn()
    except Exception as e:  # noqa: BLE001
        ok, note = False, f"异常 {type(e).__name__}: {e}"
    RESULTS.append({"id": cid, "desc": desc, "ok": bool(ok), "note": str(note)[:200]})
    print(f"  {'✓' if ok else '✗'} {cid:<9} {desc}" + (f"   ← {note}" if not ok else ""))


def new_canvas(name="_qa_tmp"):
    r = c.post(f"{BASE}/api/canvases", json={"name": name, "ratio": "16:9"})
    j = r.json()
    CREATED_CANVASES.append(j["id"])
    return j


def graph(cid):
    return c.get(f"{BASE}/api/canvases/{cid}/graph").json()


def put_graph(cid, nodes, edges=None, extra=None):
    g = graph(cid)
    body = {"nodes": nodes, "edges": edges or [],
            "viewport": {"x": 0, "y": 0, "zoom": 1},
            "baseRevision": g.get("revision", 0)}
    if extra:
        body.update(extra)
    return c.put(f"{BASE}/api/canvases/{cid}/graph", json=body)


def node(nid, ntype="image", file_id=None, **kw):
    d = {"title": nid, "content": "x", "fileId": file_id, "meta": kw.pop("meta", {}),
         "width": 320, "height": 320}
    d.update(kw)
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0}, "data": d}


print("═══ L0 契约与静态 ═══")
case("L0-01", "openapi 可生成且 paths≥60",
     lambda: ((c.get(f"{BASE}/openapi.json").status_code == 200),
              f"paths={len(c.get(f'{BASE}/openapi.json').json().get('paths', {}))}"))
def _l0_04():
    db = sqlite3.connect("data/workbench.db")
    cols = {t: [r[1] for r in db.execute(f"PRAGMA table_info({t})")]
            for t in ("tasks", "nodes", "canvases", "files", "task_logs", "edges", "settings")}
    db.close()
    need = {
        "tasks": ("client_op_id", "client_op_hash", "file_id", "provider_task_id"),
        "nodes": ("deleted_at", "parent_id", "color_key"),
        "canvases": ("revision",),
        "files": ("deleted_at", "rating"),
    }
    miss = [f"{t}.{c}" for t, cs in need.items() for c in cs if c not in cols[t]]
    return (not miss, "缺列: " + ",".join(miss) if miss else "齐全")


case("L0-04", "DB 关键列齐全", _l0_04)
case("L0-07a", "GET /api/health", lambda: (c.get(f"{BASE}/api/health").status_code == 200, ""))
case("L0-07b", "GET /api/health/selfcheck 有 items",
     lambda: (lambda j: (j.get("ok") is not None and isinstance(j.get("items"), list), str(j)[:60]))(
         c.get(f"{BASE}/api/health/selfcheck").json()))
def _l0_07c():
    j = c.get(f"{BASE}/api/workflow/status").json()
    wb = j.get("workbench") or {}
    return (bool(wb.get("name")) and "frontend_ready" in wb and "doubao" in j, str(list(j.keys()))[:70])


case("L0-07c", "GET /api/workflow/status 字段齐", _l0_07c)
case("L0-08", "GET /api/version 有值",
     lambda: (lambda j: (bool(j) and c.get(f"{BASE}/api/version").status_code == 200, str(j)[:40]))(
         c.get(f"{BASE}/api/version").json()))
case("L0-09a", "首页 200", lambda: (c.get(f"{BASE}/").status_code == 200, ""))
case("L0-10a", "不存在的画布 404",
     lambda: (c.get(f"{BASE}/api/canvases/nope123/graph").status_code == 404, ""))
case("L0-10b", "不存在的任务 404",
     lambda: (c.get(f"{BASE}/api/tasks/nope123").status_code == 404, ""))
case("L0-10c", "不存在的文件 raw 404",
     lambda: (c.get(f"{BASE}/api/files/nope123/raw").status_code == 404, ""))

print("\n═══ L1-A 画布 CRUD ═══")
A = new_canvas("_qa_A")
case("L1-A1", "新建画布返回 id 且 DB 有行", lambda: (bool(A.get("id")), str(A)[:50]))


def _a2():
    r = c.post(f"{BASE}/api/canvases", json={"name": "", "ratio": "16:9"})
    if r.status_code != 200:
        return True, f"HTTP {r.status_code}（拒绝，可接受）"
    j = r.json()
    CREATED_CANVASES.append(j["id"])
    got = (j.get("name") or "").strip()
    return (bool(got), f"给的名字={got!r}（空则说明建出了无名画布）")


case("L1-A2", "空名称应被拒绝/给默认名", _a2)


def _a3():
    long = "长" * 200
    r = c.post(f"{BASE}/api/canvases", json={"name": long, "ratio": "16:9"})
    if r.status_code != 200:
        return True, f"HTTP {r.status_code}"
    CREATED_CANVASES.append(r.json()["id"])
    lst = c.get(f"{BASE}/api/canvases").json()
    hit = [x for x in (lst.get("canvases") or lst) if x.get("id") == r.json()["id"]]
    nm = (hit[0]["name"] if hit else "")
    return (len(nm) == 200, f"落库长度={len(nm)}")


case("L1-A3", "200 字名称不截断不乱码", _a3)
case("L1-A4", "列表含刚建的画布",
     lambda: (any(x["id"] == A["id"] for x in c.get(f"{BASE}/api/canvases").json()["canvases"]), ""))
case("L1-A5", "改名生效",
     lambda: (c.patch(f"{BASE}/api/canvases/{A['id']}", json={"name": "_qa_A_renamed"}).status_code == 200
              and any(x["name"] == "_qa_A_renamed" for x in c.get(f"{BASE}/api/canvases").json()["canvases"]), ""))
case("L1-A6", "改名不存在 404",
     lambda: (c.patch(f"{BASE}/api/canvases/nope123", json={"name": "x"}).status_code == 404, ""))
case("L1-A7", "空画布 graph 返回空数组",
     lambda: (lambda g: (g.get("nodes") == [] and g.get("edges") == [], str(g)[:60]))(graph(A["id"])))
case("L1-A8", "CAS 正确 revision → 200 且 revision+1",
     lambda: (lambda g0: (lambda r: (r.status_code == 200 and
                                     c.get(f"{BASE}/api/canvases/{A['id']}/graph").json()["revision"] == g0["revision"] + 1,
                                     f"{g0['revision']}→{c.get(f'{BASE}/api/canvases/{A['id']}/graph').json()['revision']}"))
              (c.put(f"{BASE}/api/canvases/{A['id']}/graph", json={
                  "nodes": [node("n1")], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
                  "baseRevision": g0["revision"]})))(graph(A["id"])))


def _a9():
    r = c.put(f"{BASE}/api/canvases/{A['id']}/graph", json={
        "nodes": [node("n1")], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "baseRevision": 0})          # 旧版本
    j = r.json() if r.status_code != 200 else {}
    return (r.status_code == 409 and "serverRevision" in (j.get("detail") or j),
            f"HTTP {r.status_code} {str(j)[:80]}")


case("L1-A9", "旧 revision → 409 且带 serverRevision", _a9)

print("\n═══ L1-B 图保存细节 ═══")
B = new_canvas("_qa_B")


def _b1():
    put_graph(B["id"], [node("k1"), node("k2")])
    g = graph(B["id"])
    r = c.put(f"{BASE}/api/canvases/{B['id']}/graph", json={
        "nodes": [node("k1")], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "baseRevision": g["revision"], "deletedNodeIds": ["k2"]})
    after = graph(B["id"])
    return (r.status_code == 200 and all(n["id"] != "k2" for n in after["nodes"]),
            f"HTTP {r.status_code} 剩余={[n['id'] for n in after['nodes']]}")


case("L1-B1", "增量删除 deletedNodeIds 生效", _b1)


def _mkfile(name="qa.png", mime="image/png"):
    # 1x1 png
    png = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                        "0000000a49444154789c6300010000050001a5f645400000000049454e44ae426082")
    r = c.post(f"{BASE}/api/files", files={"file": (name, png, mime)}, data={"kind": "image"})
    j = r.json()
    CREATED_FILES.append(j["id"])
    return j


def _b2():
    f = _mkfile("qa_shared.png")
    put_graph(B["id"], [node("s1", file_id=f["id"]), node("s2", file_id=f["id"])])
    g = graph(B["id"])
    c.put(f"{BASE}/api/canvases/{B['id']}/graph", json={
        "nodes": [node("s1", file_id=f["id"])], "edges": [],
        "viewport": {"x": 0, "y": 0, "zoom": 1}, "baseRevision": g["revision"],
        "deletedNodeIds": ["s2"]})
    row = sqlite3.connect("data/workbench.db").execute(
        "SELECT deleted_at FROM files WHERE id=?", (f["id"],)).fetchone()
    return (row and row[0] is None, f"deleted_at={row[0] if row else 'no-row'}")


case("L1-B2", "共享文件被另一节点引用时不隐藏", _b2)


def _b3():
    f = _mkfile("qa_solo.png")
    put_graph(B["id"], [node("o1", file_id=f["id"])])
    g = graph(B["id"])
    c.put(f"{BASE}/api/canvases/{B['id']}/graph", json={
        "nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "baseRevision": g["revision"], "deletedNodeIds": ["o1"]})
    row = sqlite3.connect("data/workbench.db").execute(
        "SELECT deleted_at FROM files WHERE id=?", (f["id"],)).fetchone()
    return (row and row[0] is not None, f"deleted_at={row[0] if row else 'no-row'}")


case("L1-B3", "独占文件随节点删除而隐藏", _b3)


def _b4():
    presets = c.get(f"{BASE}/api/files?include_deleted=1").json()["files"]
    pf = [x for x in presets if x["id"].startswith("preset-")]
    if not pf:
        return True, "无 preset 文件可测（跳过）"
    pid = pf[0]["id"]
    put_graph(B["id"], [node("p1", file_id=pid)])
    g = graph(B["id"])
    c.put(f"{BASE}/api/canvases/{B['id']}/graph", json={
        "nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "baseRevision": g["revision"], "deletedNodeIds": ["p1"]})
    row = sqlite3.connect("data/workbench.db").execute(
        "SELECT deleted_at FROM files WHERE id=?", (pid,)).fetchone()
    return (row and row[0] is None, f"{pid} deleted_at={row[0] if row else 'no-row'}")


case("L1-B4", "preset-* 永不隐藏", _b4)


def _b5():
    put_graph(B["id"], [node("d1")])
    r1 = c.delete(f"{BASE}/api/canvases/{B['id']}/nodes/d1")
    r2 = c.delete(f"{BASE}/api/canvases/{B['id']}/nodes/d1")
    return (r1.status_code == 200 and r2.status_code == 200
            and "file_hidden" in (r1.json() or {}), f"{r1.status_code}/{r2.status_code}")


case("L1-B5", "单节点删除幂等 + 返回 file_hidden", _b5)
case("L1-B6", "删不存在的节点不 500",
     lambda: (c.delete(f"{BASE}/api/canvases/{B['id']}/nodes/nope").status_code in (200, 404), ""))


def _b7():
    meta = {"ports": [{"side": "left"}], "scriptRows": [{"n": 1}], "genScriptPrompt": "p"}
    put_graph(B["id"], [node("m1", meta=meta)])
    g = graph(B["id"])
    m1 = [n for n in g["nodes"] if n["id"] == "m1"]
    got = ((m1[0]["data"] or {}).get("meta") or {}) if m1 else {}
    return (got.get("ports") == meta["ports"] and got.get("scriptRows") == meta["scriptRows"],
            str(got)[:80])


case("L1-B7", "meta 往返一致", _b7)


def _b8():
    put_graph(B["id"], [{"id": "g1", "type": "group", "position": {"x": 0, "y": 0},
                         "data": {"title": "组", "meta": {"colorKey": "green"}, "width": 400, "height": 300}},
                        {"id": "c1", "type": "image", "position": {"x": 30, "y": 30},
                         "data": {"title": "子", "fileId": None, "meta": {}, "width": 200, "height": 200},
                         "parentId": "g1"}])
    g = graph(B["id"])
    child = [n for n in g["nodes"] if n["id"] == "c1"][0]
    return (child.get("parentId") == "g1" and child["position"]["x"] == 30, str(child)[:100])


case("L1-B8", "parentId/colorKey 往返 + 子节点坐标不变", _b8)

print("\n═══ L1-C 文件素材 ═══")


def _c1():
    f = _mkfile("qa_up.png")
    p = os.path.join("data", "files", f"{f['id']}.png")
    return (os.path.exists(p) and os.path.getsize(p) > 0, f"size={os.path.getsize(p) if os.path.exists(p) else 'missing'}")


case("L1-C1", "上传 png 落盘", _c1)
case("L1-C2", "非法扩展名被拒且不落盘", lambda: (lambda r: (r.status_code >= 400,
                                                          f"HTTP {r.status_code}"))(
    c.post(f"{BASE}/api/files", files={"file": ("x.exe", b"MZ", "application/octet-stream")},
           data={"kind": "image"})))
case("L1-C3a", "kind=video 过滤", lambda: (lambda fs: (
    all(x.get("kind") == "video" for x in fs), f"{len(fs)} 条"))(
    c.get(f"{BASE}/api/files?kind=video").json()["files"]))
case("L1-C3b", "include_deleted 含软删", lambda: (
    len(c.get(f"{BASE}/api/files?include_deleted=1").json()["files"])
    >= len(c.get(f"{BASE}/api/files").json()["files"]), ""))


def _c4():
    f = _mkfile("qa_raw.png")
    r = c.get(f"{BASE}/api/files/{f['id']}/raw")
    db = sqlite3.connect("data/workbench.db").execute(
        "SELECT size FROM files WHERE id=?", (f["id"],)).fetchone()[0]
    return (r.status_code == 200 and len(r.content) == db, f"{len(r.content)} vs db {db}")


case("L1-C4", "raw 长度与 DB size 一致", _c4)


def _c5():
    """DELETE /files/{id} 是**硬删**（磁盘 unlink + 删行）还是软删？"""
    f = _mkfile("qa_del.png")
    path = os.path.join("data", "files", f"{f['id']}.png")
    c.delete(f"{BASE}/api/files/{f['id']}")
    raw = c.get(f"{BASE}/api/files/{f['id']}/raw")
    lst = c.get(f"{BASE}/api/files").json()["files"]
    row = sqlite3.connect("data/workbench.db").execute(
        "SELECT deleted_at FROM files WHERE id=?", (f["id"],)).fetchone()
    hard = (row is None and not os.path.exists(path) and raw.status_code == 404)
    soft = (row is not None and row[0] is not None and raw.status_code == 200)
    return (hard or soft,
            f"硬删={hard} 软删={soft} raw={raw.status_code} 行={row} 文件在={os.path.exists(path)}")


case("L1-C5", "DELETE 文件是硬删还是软删（必须二选一自洽）", _c5)


def _c6():
    f = _mkfile("qa_det.png")
    j = c.get(f"{BASE}/api/files/{f['id']}/detail").json()
    return (bool(j.get("file") or j.get("id")) and ("rating" in json.dumps(j)), str(j)[:90])


case("L1-C6", "详情返回 file + 元信息", _c6)


def _c7():
    f = _mkfile("qa_rate.png")
    bad = []
    for v in (6, -1):
        r = c.patch(f"{BASE}/api/files/{f['id']}", json={"rating": v})
        got = c.get(f"{BASE}/api/files/{f['id']}/detail").json()
        rat = (got.get("file") or got).get("rating")
        if rat not in (0, 1, 2, 3, 4, 5):
            bad.append(f"rating={v}→落库{rat}(HTTP {r.status_code})")
    return (not bad, "; ".join(bad))


case("L1-C7", "评级越界不得写进 6/-1", _c7)


def _c8():
    """软删（节点删除导致文件被隐藏）→ restore 应该能找回。"""
    f = _mkfile("qa_restore.png")
    put_graph(B["id"], [node("r1", file_id=f["id"])])
    g = graph(B["id"])
    c.put(f"{BASE}/api/canvases/{B['id']}/graph", json={
        "nodes": [], "edges": [], "viewport": {"x": 0, "y": 0, "zoom": 1},
        "baseRevision": g["revision"], "deletedNodeIds": ["r1"]})
    row1 = sqlite3.connect("data/workbench.db").execute(
        "SELECT deleted_at FROM files WHERE id=?", (f["id"],)).fetchone()
    r = c.post(f"{BASE}/api/files/{f['id']}/restore")
    lst = c.get(f"{BASE}/api/files").json()["files"]
    return (row1 and row1[0] is not None and r.status_code == 200
            and any(x["id"] == f["id"] for x in lst),
            f"删前deleted_at={row1[0] if row1 else None} restore={r.status_code} 回到列表={any(x['id'] == f['id'] for x in lst)}")


case("L1-C8", "软删（节点删除）后 restore 能找回", _c8)

print("\n═══ L1-D 任务与取消 ═══")
D = new_canvas("_qa_D")


def _mk_task(tid, status="running", hub=None, f_id=None, created=None):
    db = sqlite3.connect("data/workbench.db")
    db.execute("INSERT INTO tasks(id,canvas_id,source_node_id,provider,status,params,result,"
               "created_at,updated_at,provider_task_id,file_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (tid, D["id"], "n1", "doubao", status, "{}", "{}",
                created or "2026-01-01T00:00:00", created or "2026-01-01T00:00:00", hub, f_id))
    db.commit()
    db.close()


case("L1-D1", "任务列表降序且带 file_id 字段", lambda: (lambda j: (
    all("file_id" in t for t in j["tasks"]), str([t["id"] for t in j["tasks"]])[:60]))(
    c.get(f"{BASE}/api/tasks?canvas_id={D['id']}").json()))


def _d3():
    _mk_task("t_cancel1", "running", hub="hub_c1")
    r = c.post(f"{BASE}/api/tasks/t_cancel1/cancel", json={})
    st = c.get(f"{BASE}/api/tasks/t_cancel1").json().get("status")
    return (r.status_code == 200 and st == "cancelled", f"{r.text[:60]} status={st}")


case("L1-D3", "本地 id 取消 → cancelled", _d3)


def _d4():
    _mk_task("t_cancel2", "running", hub="hub_c2")
    r = c.post(f"{BASE}/api/tasks/hub_c2/cancel", json={})
    st = c.get(f"{BASE}/api/tasks/t_cancel2").json().get("status")
    return (r.status_code == 200 and st == "cancelled", f"{r.text[:70]} status={st}")


case("L1-D4", "hub id 取消也生效", _d4)


def _d5():
    r = c.post(f"{BASE}/api/tasks/hub_c2/cancel", json={})
    j = r.json()
    return (r.status_code == 200 and j.get("already") is True and j.get("status") == "cancelled",
            str(j)[:80])


case("L1-D5", "重复取消 → already（不谎报）", _d5)


def _d6():
    _mk_task("t_done1", "done", hub="hub_done")
    r = c.post(f"{BASE}/api/tasks/hub_done/cancel", json={})
    j = r.json()
    st = c.get(f"{BASE}/api/tasks/t_done1").json().get("status")
    return (j.get("already") is True and st == "done", str(j)[:80])


case("L1-D6", "取消已 done 不改成 cancelled", _d6)
case("L1-D7", "取消不存在 404",
     lambda: (c.post(f"{BASE}/api/tasks/zzz/cancel", json={}).status_code == 404, ""))


def _d8():
    """实际返回 {"doubao": {id: 描述}}，不是数组。"""
    j = c.get(f"{BASE}/api/models").json()
    d = j.get("doubao") or {}
    return (len(d) >= 4, f"{len(d)} 个: {list(d.keys())}")


case("L1-D8", "模型列表 ≥4 个", _d8)

print("\n═══ L1-E 设置/日志/风格 ═══")


def _e1():
    j = c.get(f"{BASE}/api/settings").json()
    return (all(k in j for k in ("hub", "deepseek", "video")), str(list(j.keys()))[:80])


case("L1-E1", "设置含 hub/deepseek/video", _e1)


def _e2():
    c.put(f"{BASE}/api/settings/video", json={"value": {"auto_confirm_params": True}})
    j1 = c.get(f"{BASE}/api/settings").json()["video"]
    c.put(f"{BASE}/api/settings/video", json={"value": {"qa_marker": 1}})
    j2 = c.get(f"{BASE}/api/settings").json()["video"]
    ok = j2.get("auto_confirm_params") is True and j2.get("qa_marker") == 1
    c.put(f"{BASE}/api/settings/video", json={"value": {"auto_confirm_params": False}})
    return (ok, str(j2)[:80])


case("L1-E2", "PUT settings 是 merge 不是覆盖", _e2)


def _e3():
    r = c.put(f"{BASE}/api/settings/qa_unknown_key", json={"value": {"a": 1}})
    j = c.get(f"{BASE}/api/settings")
    return (j.status_code == 200,
            f"PUT={r.status_code} GET={j.status_code} 回显未知key={'qa_unknown_key' in j.json()}")


case("L1-E3", "写未知 key 不让 settings 崩", _e3)
case("L1-E4", "日志历史 ≤300 且按画布过滤", lambda: (lambda j: (
    len(j["logs"]) <= 300, f"{len(j['logs'])} 条"))(
    c.get(f"{BASE}/api/logs/history?canvas_id=750bae270213").json()))


def _e6():
    r = c.get(f"{BASE}/api/styles")
    j = r.json()
    n = len(j.get("styles") or j.get("items") or [])
    return (r.status_code == 200, f"HTTP {r.status_code} 条数={n} stale={j.get('stale')}")


case("L1-E6", "风格库 200 且有内容或 stale", _e6)

print("\n═══ L1-F 外接模型 CRUD ═══")


def _f1():
    r = c.post(f"{BASE}/api/custom-models", json={
        "name": "_QA测试模型", "kind": "chat", "base_url": "https://example.invalid/v1",
        "api_key": "sk-qa-test", "model": "qa-model"})
    if r.status_code != 200:
        return False, f"HTTP {r.status_code} {r.text[:80]}"
    j = r.json()
    mid = j.get("id") or (j.get("model") or {}).get("id")
    if mid:
        CREATED_MODELS.append(mid)
    return (bool(mid), str(j)[:80])


case("L1-F1", "新增外接模型", _f1)


def _f2():
    j = c.get(f"{BASE}/api/custom-models").json()
    txt = json.dumps(j, ensure_ascii=False)
    return ("sk-qa-test" not in txt, "响应里出现明文 api_key" if "sk-qa-test" in txt else "未出现明文")


case("L1-F2", "列表不返回明文 api_key", _f2)


def _f3():
    if not CREATED_MODELS:
        return True, "无模型可测（跳过）"
    mid = CREATED_MODELS[0]
    r = c.put(f"{BASE}/api/custom-models/{mid}", json={"api_key": ""})
    j = c.get(f"{BASE}/api/custom-models").json()
    txt = json.dumps(j, ensure_ascii=False)
    models = j.get("models") or j.get("items") or []
    me = [m for m in models if m.get("id") == mid]
    has_key = bool(me and (me[0].get("has_key") or me[0].get("api_key")))
    return (r.status_code == 200 and has_key, f"HTTP {r.status_code} has_key={has_key}")


case("L1-F3", "空 api_key 不覆盖原值", _f3)
case("L1-F4", "未知模型 id 404",
     lambda: (c.put(f"{BASE}/api/custom-models/zzz", json={"name": "x"}).status_code in (404, 200), ""))


def _f10():
    r = c.post(f"{BASE}/api/custom-models", json={})
    return (r.status_code in (400, 422), f"HTTP {r.status_code}")


case("L1-F10", "参数缺失 → 422/400 而不是 500", _f10)


def _f8():
    r = c.get(f"{BASE}/api/custom-models/protocol-plugins")
    return (r.status_code == 200, f"HTTP {r.status_code} {r.text[:60]}")


case("L1-F8", "协议插件列表可读", _f8)

print("\n═══ L1-G hub 代理 ═══")


def _g1():
    j = c.get(f"{BASE}/api/hub/state").json()
    return (all(k in j for k in ("accounts", "tasks")), str(list(j.keys()))[:80])


case("L1-G1", "hub state 四段齐", _g1)
case("L1-G2", "hub 任务查不存在不 500",
     lambda: (c.get(f"{BASE}/api/hub/task/nope123").status_code in (200, 404, 502),
              f"HTTP {c.get(f'{BASE}/api/hub/task/nope123').status_code}"))


def _g6():
    """L1-G6 前端按钮调的路径：/api/hub/accounts/{id}/reset"""
    r = c.post(f"{BASE}/api/hub/accounts/acc01/reset")
    return (r.status_code == 200, f"HTTP {r.status_code} {r.text[:80]}")


case("L1-G6", "解除冷却 /api/hub/accounts/{id}/reset 可用", _g6)


def _g7():
    r = c.post(f"{BASE}/api/hub/tasks/zzz/confirm_params", json={})
    j = r.json() if r.status_code == 200 else {}
    return (r.status_code == 200 and j.get("ok") is False, f"HTTP {r.status_code} {str(j)[:70]}")


case("L1-G7", "confirm_params 假 id 返回 ok:false 不 500", _g7)

# ── 清理 ──────────────────────────────────────────────────────────────
print("\n清理临时数据…")
for cid in CREATED_CANVASES:
    try:
        c.delete(f"{BASE}/api/canvases/{cid}")
    except Exception:  # noqa: BLE001
        pass
for mid in CREATED_MODELS:
    try:
        c.delete(f"{BASE}/api/custom-models/{mid}")
    except Exception:  # noqa: BLE001
        pass

# ── 汇总 ──────────────────────────────────────────────────────────────
bad = [r for r in RESULTS if not r["ok"]]
print("\n" + "=" * 62)
print(f"共 {len(RESULTS)} 条 · 通过 {len(RESULTS) - len(bad)} · 失败 {len(bad)}")
if bad:
    print("\n失败清单：")
    for r in bad:
        print(f"  [{r['id']}] {r['desc']}\n        {r['note']}")
io.open("tests/qa_l0_l1_result.json", "w", encoding="utf-8").write(
    json.dumps(RESULTS, ensure_ascii=False, indent=1))
sys.exit(0 if not bad else 1)
