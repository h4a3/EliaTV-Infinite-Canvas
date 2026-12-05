# -*- coding: utf-8 -*-
"""画布 / 节点 / 连线 CRUD 与整图持久化。"""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..db import execute, new_id, now, query, query_one, set_setting, transaction

router = APIRouter(prefix="/api/canvases", tags=["canvases"])


class CanvasIn(BaseModel):
    # 允许不传：auto_name=True 时由服务端按「画布 N」算名（用户 2026-10-25：
    # 前端算会重名 —— 新建后本地列表没刷新，连点几次出现「画布3 画布3」）。
    name: str = ""
    viewport: dict | None = None
    ratio: str = "16:9"   # 主界面新建时选的默认比例
    # 所属工作区（2026-10-25）：空 = 默认工作区。画布列表只显示同工作区的画布。
    workspace: str | None = None
    # 是否属于工作区体系：False = 旧画布（不进入任何工作区的画布列表）。
    in_workspace: bool | None = None
    # True = **由服务端算名字**（画布 N，N = 同工作区内已有最大号 + 1）。
    # 为什么放服务端：前端列表在新建后没及时刷新，连点几次会算出重名
    # （用户 2026-10-25 实测：画布1 画布2 画布3 画布3）。
    auto_name: bool | None = None


class CanvasPatch(BaseModel):
    name: str | None = None
    viewport: dict | None = None
    workspace: str | None = None
    # 加入工作区体系（改工作区名时把当前画布带进去）
    in_workspace: bool | None = None


class NodeIn(BaseModel):
    id: str
    type: str
    position: dict
    data: dict = {}
    # 编组（2026-10-18）：子节点指向的组容器 id，及组容器自己的底色。
    # 这两个字段以前没声明 → pydantic 直接把前端传来的值丢掉，
    # 于是刷新后组就散了（用户报「打组后刷新自动解组」）。
    parentId: str | None = None
    colorKey: str | None = None


class EdgeIn(BaseModel):
    id: str
    source: str
    target: str
    sourceHandle: str | None = None
    targetHandle: str | None = None


class GraphIn(BaseModel):
    nodes: list[NodeIn]
    edges: list[EdgeIn]
    viewport: dict | None = None
    deletedNodeIds: list[str] = []
    deletedEdgeIds: list[str] = []
    # 乐观锁：客户端读到的画布版本号。服务端当前版本与之不符 → 409，
    # 前端保留本地草稿而不是静默覆盖（对齐 BeefTV 的 revision CAS）。
    # None = 不校验（首次保存 / 老客户端）。
    baseRevision: int | None = None


def _touch(canvas_id: str) -> None:
    execute("UPDATE canvases SET updated_at=? WHERE id=?", (now(), canvas_id))


@router.get("")
async def list_canvases():
    rows = query(
        """SELECT c.*,
                  (SELECT COUNT(*) FROM nodes n WHERE n.canvas_id=c.id) AS node_count
           FROM canvases c ORDER BY c.updated_at DESC""")
    # 附上每个画布的默认比例（存在 settings 里，不占主表列）
    prefs = {
        r["key"].split(":", 1)[1]: (json.loads(r["value"]) or {}).get("ratio", "16:9")
        for r in query("SELECT key, value FROM settings WHERE key LIKE 'canvas_pref:%'")
    }
    for r in rows:
        r["ratio"] = prefs.get(r["id"], "16:9")
    return {"canvases": rows}


@router.post("")
async def create_canvas(body: CanvasIn):
    name = body.name.strip() or "未命名画布"
    cid = new_id()
    ws = (getattr(body, "workspace", "") or "").strip()
    ws_flag = 1 if getattr(body, "in_workspace", None) else 0
    # ⚠️ 兜底（用户 2026-11-07 反馈「新建项目应该是画布 1」时发现的脏数据）：
    #    历史上有 `ws_flag=1` 但 `workspace=''` 的画布 → 它们全挤在"空工作区"里，
    #    auto_name 按空工作区算最大号 → 新建出来是「画布 4」而不是「画布 1」。
    #    这里强制：**声明属于工作区就必须有名字**，没给就自动分配一个。
    if ws_flag and not ws:
        max_n = 0
        for r in query("SELECT workspace FROM canvases WHERE workspace LIKE '未命名工作区%'"):
            m = re.match(r"^未命名工作区\s*(\d+)$", (r["workspace"] or "").strip())
            if m:
                max_n = max(max_n, int(m.group(1)))
        ws = f"未命名工作区 {max_n + 1}"
    if getattr(body, "auto_name", None):
        # 同工作区内已有「画布 N」的最大号 + 1（服务端算，天然不重名）
        max_no = 0
        for r in query("SELECT name FROM canvases WHERE workspace=?", (ws,)):
            m = re.match(r"^画布\s*(\d+)$", (r["name"] or "").strip())
            if m:
                max_no = max(max_no, int(m.group(1)))
        name = f"画布 {max_no + 1}"
    execute("INSERT INTO canvases(id,name,created_at,updated_at,workspace,ws_flag) VALUES(?,?,?,?,?,?)",
            (cid, name, now(), now(), ws, ws_flag))
    # 默认比例：主界面新建时可选，写进 settings 供卡片徽章与筛选使用
    ratio = (getattr(body, "ratio", "") or "16:9").strip()
    if ratio:
        set_setting(f"canvas_pref:{cid}", {"ratio": ratio})
    return query_one("SELECT * FROM canvases WHERE id=?", (cid,))


class WorkspaceRenameIn(BaseModel):
    """工作区改名：把 from 工作区下**所有画布**改成 to（用户 2026-10-25：
    左上角第二个元素是「工作区名」，改名要整组一起改）。"""
    frm: str
    to: str


@router.patch("/workspace")
async def rename_workspace(body: WorkspaceRenameIn):
    old = (body.frm or "").strip()
    new = (body.to or "").strip()
    if not new:
        raise HTTPException(400, "工作区名不能为空")
    rows = query("SELECT id FROM canvases WHERE workspace=?", (old,))
    for r in rows:
        execute("UPDATE canvases SET workspace=?, updated_at=? WHERE id=?",
                (new, now(), r["id"]))
    return {"updated": len(rows), "workspace": new}


@router.patch("/{canvas_id}")
async def patch_canvas(canvas_id: str, body: CanvasPatch):
    row = query_one("SELECT * FROM canvases WHERE id=?", (canvas_id,))
    if not row:
        raise HTTPException(404, "画布不存在")
    if body.name is not None and body.name.strip():
        execute("UPDATE canvases SET name=?, updated_at=? WHERE id=?",
                (body.name.strip(), now(), canvas_id))
    if body.viewport is not None:
        execute("UPDATE canvases SET viewport=?, updated_at=? WHERE id=?",
                (json.dumps(body.viewport), now(), canvas_id))
    if body.workspace is not None:
        execute("UPDATE canvases SET workspace=?, updated_at=? WHERE id=?",
                (body.workspace.strip(), now(), canvas_id))
    if body.in_workspace is not None:
        execute("UPDATE canvases SET ws_flag=?, updated_at=? WHERE id=?",
                (1 if body.in_workspace else 0, now(), canvas_id))
    return query_one("SELECT * FROM canvases WHERE id=?", (canvas_id,))


@router.delete("/{canvas_id}")
async def delete_canvas(canvas_id: str, group: int = 0):
    """删除画布。`group=1` 时**连同所在工作区的其它画布一起删**
    （用户 2026-10-25：「删除项目 → 连整组一起删」；单张删除走默认分支）。"""
    ids = [canvas_id]
    if group:
        row = query_one("SELECT workspace FROM canvases WHERE id=?", (canvas_id,))
        ws = (row or {}).get("workspace") or ""
        if ws:
            ids = [r["id"] for r in query("SELECT id FROM canvases WHERE workspace=?", (ws,))]
    marks = ",".join("?" * len(ids))
    transaction([
        (f"DELETE FROM edges WHERE canvas_id IN ({marks})", tuple(ids)),
        (f"DELETE FROM nodes WHERE canvas_id IN ({marks})", tuple(ids)),
        # ⚠️ 日志和任务也要一起删：画布没了，它们永远不会再被显示，
        #    只会一直躺在表里（自检时发现 6 条孤儿日志 + 83 条孤儿任务）。
        (f"DELETE FROM task_logs WHERE canvas_id IN ({marks})", tuple(ids)),
        (f"DELETE FROM tasks WHERE canvas_id IN ({marks})", tuple(ids)),
        (f"DELETE FROM canvases WHERE id IN ({marks})", tuple(ids)),
    ])
    return {"ok": True, "deleted": len(ids)}


def _node_to_client(r: dict) -> dict:
    meta = json.loads(r["meta"] or "{}")
    # 动态端口存在 meta 里（nodes 表无 ports 列），这里提升回 data.ports，
    # 前端 hydrate 后就能直接渲染端口组。
    ports = meta.get("ports") if isinstance(meta, dict) else None
    return {
        "id": r["id"],
        "type": r["type"],
        "position": {"x": r["x"], "y": r["y"]},
        # 编组层级：老库没有这两列时（迁移失败/未升级）取 None，前端会当顶层节点处理
        "parentId": r.get("parent_id"),
        "data": {
            "title": r["title"],
            "content": r["content"],
            "fileId": r["file_id"],
            "meta": meta,
            "width": r["width"],
            "height": r["height"],
            "colorKey": r.get("color_key"),
            "ports": ports if isinstance(ports, dict) else None,
        },
    }


@router.get("/{canvas_id}/graph")
async def get_graph(canvas_id: str):
    if not query_one("SELECT id FROM canvases WHERE id=?", (canvas_id,)):
        raise HTTPException(404, "画布不存在")
    nodes = [_node_to_client(r) for r in
             query("SELECT * FROM nodes WHERE canvas_id=? ORDER BY created_at", (canvas_id,))]
    edges = [
        {
            "id": r["id"],
            "source": r["source"],
            "target": r["target"],
            "sourceHandle": r["source_handle"],
            "targetHandle": r["target_handle"],
        }
        for r in query("SELECT * FROM edges WHERE canvas_id=?", (canvas_id,))
    ]
    row = query_one("SELECT viewport, revision FROM canvases WHERE id=?", (canvas_id,))
    return {
        "nodes": nodes,
        "edges": edges,
        "viewport": json.loads(row["viewport"]) if row else {"x": 0, "y": 0, "zoom": 1},
        "revision": (row["revision"] if row and row["revision"] is not None else 0),
    }


def _fids_used_by_others(fids: set[str], removing: set[str]) -> set[str]:
    """返回 fids 里**仍被其它存活节点引用**的那些（这些不能标记删除）。

    ⚠️⚠️ 为什么必须有这个判断（用户 2026-10-23 报「图片节点数据被清除了」）：
      删节点时原来**无条件** `UPDATE files SET deleted_at=...` →
      可有些文件是**多个节点共用**的：
        · 预置首帧/尾帧 `preset-frame-start` / `preset-frame-end`
          —— 每个「首帧/尾帧」预置节点都用同一张图，而且**跨画布共享**；
        · 同一张上传图被拖到多个节点上。
      删掉其中任意一个节点 → 文件被标记删除 → **其余所有引用它的节点全部裂图**。

    ✅ 所以只有「删完之后再没有任何存活节点引用它」才允许隐藏。
    ⚠️ 必须**跨画布**统计：预置素材是所有画布共用同一份 file 记录。
    """
    if not fids:
        return set()
    marks = ",".join("?" * len(fids))
    params: list = list(fids)
    sql = (f"SELECT DISTINCT file_id FROM nodes "
           f"WHERE deleted_at IS NULL AND file_id IN ({marks})")
    if removing:
        sql += f" AND id NOT IN ({','.join('?' * len(removing))})"
        params += list(removing)
    return {r["file_id"] for r in query(sql, tuple(params))}


def _should_hide_file(fid: str) -> bool:
    """预置素材（preset-*）是应用自带的共享资源，**永远不隐藏**。"""
    return bool(fid) and not fid.startswith("preset-")


@router.put("/{canvas_id}/graph")
async def put_graph(canvas_id: str, body: GraphIn):
    row = query_one("SELECT id, revision FROM canvases WHERE id=?", (canvas_id,))
    if not row:
        raise HTTPException(404, "画布不存在")

    # ── 乐观锁（CAS）──────────────────────────────────────────────
    # 这个接口是全量覆盖（INSERT OR REPLACE）。之前旧标签页会把新内容盖掉，
    # 只能靠给 fileId / width/height 打补丁来挡 —— 治标。
    # 这里改成真正的版本号：客户端提交它读到的 revision，
    # 服务端不一致就 409，让前端停下来问用户「远端更新了，要覆盖还是保留草稿」。
    cur_rev = row["revision"] if row["revision"] is not None else 0
    if body.baseRevision is not None and body.baseRevision != cur_rev:
        raise HTTPException(409, {
            "error": "画布已被其他页面更新",
            "serverRevision": cur_rev,
            "yourRevision": body.baseRevision,
        })

    ts = now()
    deleted_node_ids = set(body.deletedNodeIds)
    deleted_edge_ids = set(body.deletedEdgeIds)

    stmts: list[tuple[str, tuple]] = []
    # 只删除前端明确标记删除的节点/边；没有标记的一律保留，
    # 避免旧页面/刷新前的状态把“正在生成的视频节点”覆盖丢。
    # ⚠️ 先把「这些节点引用了哪些 file」收集起来，删完节点后再判断
    #    还有没有别的节点在用 —— 共用文件不能标记删除（见 _fids_used_by_others）。
    candidate_fids: set[str] = set()
    for nid in deleted_node_ids:
        row = query_one("SELECT file_id FROM nodes WHERE id=? AND canvas_id=?", (nid, canvas_id))
        if row and _should_hide_file(row["file_id"] or ""):
            candidate_fids.add(row["file_id"])
        stmts.append(("DELETE FROM nodes WHERE id=? AND canvas_id=?", (nid, canvas_id)))
        stmts.append(("DELETE FROM edges WHERE (source=? OR target=?) AND canvas_id=?",
                      (nid, nid, canvas_id)))
    # ⚠️ 只有「删完之后再没有存活节点引用」的文件才隐藏。
    #    `deleted_node_ids` 里这些节点已经在上面排进删除语句，这里把它们
    #    从「引用者」里排除掉再统计一次。
    still_used = _fids_used_by_others(candidate_fids, deleted_node_ids)
    for fid in candidate_fids - still_used:
        stmts.append(("UPDATE files SET deleted_at=? WHERE id=? AND deleted_at IS NULL",
                      (ts, fid)))
    for eid in deleted_edge_ids:
        stmts.append(("DELETE FROM edges WHERE id=? AND canvas_id=?", (eid, canvas_id)))

    # 写入/更新前端提交的节点
    for n in body.nodes:
        meta = n.data.get("meta") or {}
        # 动态端口（用户 2026-10-18 加）：前端可能放在 data.ports，也可能已在 meta 里。
        # nodes 表**没有 ports 列**，所以统一收进 `meta`（它是整列往返的自由 JSON），
        # 不额外改表结构 —— 老库升级才能免掉一次迁移风险。
        ports = n.data.get("ports")
        if ports is None and isinstance(meta, dict):
            ports = meta.get("ports")
        if ports:
            ins = ports.get("inputs") if isinstance(ports, dict) else None
            outs = ports.get("outputs") if isinstance(ports, dict) else None
            if isinstance(ins, list) or isinstance(outs, list):
                meta = dict(meta)
                meta["ports"] = {
                    "inputs": [x for x in (ins or []) if isinstance(x, str)],
                    "outputs": [x for x in (outs or []) if isinstance(x, str)],
                }
                n.data["ports"] = meta["ports"]
        # 防「旧页面覆盖」：前端内存里没有 fileId（还没加载完/旧标签页）时，
        # 不能把库里已有的图片、视频抹掉 —— 那些是真实生成/上传的成果。
        # 只在节点确实要清空时（delivered via 明确的清空动作）才允许置空。
        incoming_fid = n.data.get("fileId")
        if not incoming_fid:
            prev = query_one(
                "SELECT file_id FROM nodes WHERE id=? AND canvas_id=?", (n.id, canvas_id))
            if prev and prev["file_id"]:
                n.data["fileId"] = prev["file_id"]
        # 同样的保护要给 width/height：图片节点生成后会按「所选比例」定下节点尺寸，
        # 旧标签页内存里没有这两个字段，提交 null 会把比例设置覆盖回默认值。
        # 只有用户手动拖过节点（拖完 width 就有值）才允许覆盖。
        if n.data.get("width") is None and n.data.get("height") is None:
            prev = query_one(
                "SELECT width, height FROM nodes WHERE id=? AND canvas_id=?",
                (n.id, canvas_id))
            if prev and (prev["width"] or prev["height"]):
                n.data["width"] = prev["width"]
                n.data["height"] = prev["height"]
        stmts.append((
            "INSERT OR REPLACE INTO nodes(id,canvas_id,type,x,y,width,height,title,content,file_id,meta,"
            "parent_id,color_key,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (n.id, canvas_id, n.type, float(n.position.get("x", 0)),
             float(n.position.get("y", 0)), n.data.get("width"), n.data.get("height"),
             (n.data.get("title") or "")[:200], n.data.get("content") or "",
             n.data.get("fileId"), json.dumps(meta, ensure_ascii=False),
             # 自己指向自己会让 React Flow 死循环，直接丢弃
             (None if n.parentId == n.id else n.parentId), n.colorKey, ts, ts)))
    # 写入/更新前端提交的边
    for e in body.edges:
        stmts.append((
            "INSERT OR REPLACE INTO edges(id,canvas_id,source,target,source_handle,target_handle) "
            "VALUES(?,?,?,?,?,?)",
            (e.id, canvas_id, e.source, e.target, e.sourceHandle, e.targetHandle)))
    stmts.append(("UPDATE canvases SET updated_at=?, viewport=?, revision=revision+1 WHERE id=?",
                  (ts, json.dumps(body.viewport or {}), canvas_id)))
    transaction(stmts)
    return {"ok": True, "nodes": len(body.nodes), "edges": len(body.edges),
            "revision": cur_rev + 1}


@router.delete("/{canvas_id}/nodes/{node_id}")
async def delete_node(canvas_id: str, node_id: str):
    """删除单个节点（含它的连线）。幂等：节点不存在也返回 ok。

    前端删除节点时会立刻调用这里，不再只依赖 800ms 防抖的全量图保存 ——
    那条链路只要漏一次（刷新、退出、请求被取消），节点就会"复活"。
    """
    if not query_one("SELECT id FROM canvases WHERE id=?", (canvas_id,)):
        raise HTTPException(404, "画布不存在")
    stmts = [
        ("DELETE FROM nodes WHERE id=? AND canvas_id=?", (node_id, canvas_id)),
        ("DELETE FROM edges WHERE (source=? OR target=?) AND canvas_id=?", (node_id, node_id, canvas_id)),
        ("UPDATE canvases SET updated_at=? WHERE id=?", (now(), canvas_id)),
    ]
    # 画布上删掉图片/视频节点时，同步把素材库里对应的文件隐藏起来，
    # 让「素材库」和画布状态一致（撤销删除时前端会调 /files/{id}/restore 恢复）。
    # ⚠️⚠️ 但**共用文件不能隐藏**（用户 2026-10-23 报「图片节点数据被清除了」）：
    #    预置首帧/尾帧是跨画布共享的同一张图，同 id 的上传图也可能被拖到多个节点。
    #    无条件隐藏会让其它节点全部裂图。见 `_fids_used_by_others`。
    row = query_one("SELECT file_id FROM nodes WHERE id=? AND canvas_id=?", (node_id, canvas_id))
    fid = row["file_id"] if row else None
    if fid and _should_hide_file(fid):
        if _fids_used_by_others({fid}, {node_id}):
            fid = None      # 还有别的节点在用 → 不隐藏
    elif fid and not _should_hide_file(fid):
        fid = None          # preset-* 共享素材 → 永远不隐藏
    if fid:
        stmts.insert(0, ("UPDATE files SET deleted_at=? WHERE id=? AND deleted_at IS NULL",
                         (now(), fid)))
    transaction(stmts)
    return {"ok": True, "deleted": node_id, "file_hidden": fid}
