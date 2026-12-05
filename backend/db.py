# -*- coding: utf-8 -*-
"""SQLite 存储层：画布 / 节点 / 连线 / 文件 / 设置 / 生成任务 / 对话记录。

全部数据落在本项目 data/ 目录（workbench.db + files/ + ds_profiles/），
整目录拷贝即完成备份，浏览器缓存不影响任何数据。

桌面端（Electron）说明：装到 Program Files 后项目目录是**只读**的，
所以允许用环境变量 `ELIA_DATA_DIR` 把数据目录指到别处（桌面端指到用户数据目录）。
不设这个变量时行为和以前完全一样。
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

# 桌面端可重定向数据目录；默认仍是项目下的 data/
_DATA_ENV = (os.environ.get("ELIA_DATA_DIR") or "").strip()
DATA_DIR = Path(_DATA_ENV) if _DATA_ENV else Path(__file__).resolve().parent.parent / "data"
FILES_DIR = DATA_DIR / "files"
PROFILES_DIR = DATA_DIR / "ds_profiles"
DB_PATH = DATA_DIR / "workbench.db"

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS canvases(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  viewport TEXT NOT NULL DEFAULT '{"x":0,"y":0,"zoom":1}',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS nodes(
  id TEXT PRIMARY KEY,
  canvas_id TEXT NOT NULL,
  type TEXT NOT NULL,
  x REAL NOT NULL DEFAULT 0,
  y REAL NOT NULL DEFAULT 0,
  width REAL,
  height REAL,
  title TEXT NOT NULL DEFAULT '',
  content TEXT NOT NULL DEFAULT '',
  file_id TEXT,
  meta TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_nodes_canvas ON nodes(canvas_id);
CREATE TABLE IF NOT EXISTS edges(
  id TEXT PRIMARY KEY,
  canvas_id TEXT NOT NULL,
  source TEXT NOT NULL,
  target TEXT NOT NULL,
  source_handle TEXT,
  target_handle TEXT
);
CREATE INDEX IF NOT EXISTS idx_edges_canvas ON edges(canvas_id);
CREATE TABLE IF NOT EXISTS files(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  mime TEXT NOT NULL,
  kind TEXT NOT NULL,
  size INTEGER NOT NULL DEFAULT 0,
  path TEXT NOT NULL,
  created_at TEXT NOT NULL,
  rating INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS settings(
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks(
  id TEXT PRIMARY KEY,
  canvas_id TEXT,
  source_node_id TEXT,
  provider TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  params TEXT NOT NULL DEFAULT '{}',
  result TEXT NOT NULL DEFAULT '{}',
  error TEXT,
  provider_task_id TEXT,
  file_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
-- 按画布持久化的运行日志（用户 2026-10-21：「一个画布一个视频日志，刷新/重启不丢」）
-- ⚠️ 只存「视频日志 / 豆包」这两类跟生成有关的内容（访问日志、系统噪音不入库），
--    否则一天就几十万行。任务 id 用 hub 的任务号，canvas_id 在做映射时补上。
CREATE TABLE IF NOT EXISTS task_logs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  canvas_id TEXT,
  task_id TEXT,
  source TEXT NOT NULL,
  level TEXT NOT NULL DEFAULT 'info',
  message TEXT NOT NULL,
  ts TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_task_logs_canvas ON task_logs(canvas_id, id);

CREATE TABLE IF NOT EXISTS chat_messages(
  id TEXT PRIMARY KEY,
  account_id TEXT NOT NULL,
  canvas_id TEXT,
  project_id TEXT,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  created_at TEXT NOT NULL
);
"""


def init() -> None:
    global _conn
    for d in (DATA_DIR, FILES_DIR, PROFILES_DIR):
        d.mkdir(parents=True, exist_ok=True)
    _conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    _conn.row_factory = sqlite3.Row
    _conn.execute("PRAGMA journal_mode=WAL")
    _conn.executescript(SCHEMA)
    # 老库迁移：chat_messages 补充 project_id 列
    cols = [r["name"] for r in _conn.execute("PRAGMA table_info(chat_messages)").fetchall()]
    if "project_id" not in cols:
        _conn.execute("ALTER TABLE chat_messages ADD COLUMN project_id TEXT")
    # 节点软删除标记（回收站功能已移除，字段保留不再使用，避免迁移风险）
    try:
        _conn.execute("ALTER TABLE nodes ADD COLUMN deleted_at TEXT")
    except Exception:
        pass
    # 素材库文件软删除标记：在画布上删掉图片节点时，对应文件被隐藏；
    # 撤销删除时恢复。NULL = 正常显示。
    try:
        _conn.execute("ALTER TABLE files ADD COLUMN deleted_at TEXT")
    except Exception:
        pass
    try:
        _conn.execute("CREATE INDEX IF NOT EXISTS idx_nodes_deleted ON nodes(canvas_id, deleted_at)")
    except Exception:
        pass
    # ── 素材评分（2026-10-21：详情面板里可点的星级）──
    # 0 = 未评分；1~5 = 星级。单独一列，别塞进 name/notes 里。
    try:
        _conn.execute("ALTER TABLE files ADD COLUMN rating INTEGER NOT NULL DEFAULT 0")
    except Exception:
        pass
    # ── 画布归属工作区（2026-10-25）：左上角「未命名工作区 / 画布 1」两层结构。
    # workspace = 所属工作区名（空串 = 默认工作区）。
    # 同一工作区下的画布才会出现在对方的画布列表里（「不能读取全部项目」）。
    try:
        _conn.execute("ALTER TABLE canvases ADD COLUMN workspace TEXT NOT NULL DEFAULT ''")
    except Exception:
        pass
    # ws_flag：是否属于「工作区体系」。0 = 旧画布（改名前就存在的那些，
    # 不该出现在工作区的画布列表里）；1 = 通过工作区新建/加入的画布。
    try:
        _conn.execute("ALTER TABLE canvases ADD COLUMN ws_flag INTEGER NOT NULL DEFAULT 0")
    except Exception:
        pass
    # ── 任务幂等键：重复提交同一个 client_operation_id 直接返回既有任务 ──
    # 生图/生视频是**付费**调用，网络抖动时前端重试很可能变成重复扣费。
    # 客户端每次提交带一个稳定的 op id，后端据此去重（对齐 BeefTV 的
    # client_operation_id 唯一索引）。NULL 表示老数据/未带键，不参与去重。
    try:
        _conn.execute("ALTER TABLE tasks ADD COLUMN client_op_id TEXT")
    except Exception:
        pass
    # ── 幂等键的「请求体指纹」（2026-10-23，对齐 BeefTV 的 ClientOperationHash）──
    # 只按 client_op_id 去重有个漏洞：**同一个 id 换了提示词/参数**也会被当成
    # 「重复提交」而静默返回旧任务 —— 用户会以为新参数生效了，其实没有。
    # 存一份请求体的 sha256：同 id 同指纹才去重，同 id 不同指纹直接 409。
    try:
        _conn.execute("ALTER TABLE tasks ADD COLUMN client_op_hash TEXT")
    except Exception:
        pass
    try:
        _conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_client_op "
                       "ON tasks(client_op_id) WHERE client_op_id IS NOT NULL")
    except Exception:
        pass

    # ── 编组：父子关系 + 组底色（2026-10-18）──
    # 组的层级以前只活在前端内存里（React Flow 的 parentId），整图保存时
    # 被 pydantic 直接丢掉 → 用户报「打组后刷新自动解组」。
    # parent_id 存子节点指向的组容器 id；color_key 存组的底色（gray/green/…）。
    for sql in (
        "ALTER TABLE nodes ADD COLUMN parent_id TEXT",
        "ALTER TABLE nodes ADD COLUMN color_key TEXT",
    ):
        try:
            _conn.execute(sql)
        except Exception:
            pass
    try:
        _conn.execute("CREATE INDEX IF NOT EXISTS idx_nodes_parent ON nodes(parent_id)")
    except Exception:
        pass

    # ── 画布版本号（乐观锁 / CAS）──
    # 之前 put_graph 是 INSERT OR REPLACE 全量覆盖，旧标签页会把新内容覆盖掉
    # （已为 fileId / width/height 各打过一次保护补丁）。这里加真正的版本号：
    # 前端提交时带上它读到的 revision，服务端不匹配就返回 409，
    # 前端保留本地草稿而不是静默覆盖。
    try:
        _conn.execute("ALTER TABLE canvases ADD COLUMN revision INTEGER DEFAULT 0")
    except Exception:
        pass
    _conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_messages_project ON chat_messages(project_id, account_id)")
    _conn.commit()


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def resolve_file_path(stored: str) -> Path:
    """把 `files.path` 里存的路径**重定位到当前仓库**。

    ⚠️⚠️ 为什么需要它（2026-10-25 项目改名时踩到）：
    `files.path` 存的是**绝对路径**（`E:\\Infinite-canvas\\data\\files\\xxx.png`），
    仓库一改名 / 换盘符 → **所有历史素材全部 404**（缩略图空白、视频播不了、下载失败），
    而 `files` 表里 587 行路径集体失效，肉眼很难联想到是「目录改名」造成的。

    ✅ 读的时候统一走这个函数：
       ① 存的路径还在 → 直接用；
       ② 不在 → 按 `data/files/` / `data/profiles/` 片段**重新拼到当前仓库**再试。

    （写入端仍存绝对路径 —— 当前仓库的绝对路径是正确的；
      真正的保险是**读端**这一层。）
    """
    if not stored:
        return Path(stored)
    p = Path(stored)
    try:
        if p.exists():
            return p
    except OSError:  # noqa: BLE001  路径过长/非法等
        pass
    s = str(stored).replace("\\", "/")
    for marker, base in (("data/files/", FILES_DIR), ("data/profiles/", PROFILES_DIR)):
        i = s.rfind(marker)
        if i >= 0:
            cand = base / s[i + len(marker):]
            try:
                if cand.exists():
                    return cand
            except OSError:  # noqa: BLE001
                pass
    return p


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def query(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    assert _conn is not None, "db.init() 未调用"
    with _lock:
        rows = _conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def query_one(sql: str, params: tuple = ()) -> dict[str, Any] | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple = ()) -> None:
    assert _conn is not None, "db.init() 未调用"
    with _lock:
        _conn.execute(sql, params)
        _conn.commit()


def transaction(statements: list[tuple[str, tuple]]) -> None:
    assert _conn is not None, "db.init() 未调用"
    with _lock:
        try:
            for sql, params in statements:
                _conn.execute(sql, params)
            _conn.commit()
        except Exception:
            _conn.rollback()
            raise


# -- 设置（JSON 值） -------------------------------------------------------

def get_setting(key: str, default: Any = None) -> Any:
    row = query_one("SELECT value FROM settings WHERE key=?", (key,))
    if not row:
        return default
    try:
        return json.loads(row["value"])
    except (json.JSONDecodeError, TypeError):
        return default


def set_setting(key: str, value: Any) -> None:
    execute(
        "INSERT INTO settings(key,value) VALUES(?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value, ensure_ascii=False)),
    )
