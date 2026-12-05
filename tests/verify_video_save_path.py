# -*- coding: utf-8 -*-
"""验证「豆包任务 done → 视频落盘」这条路径真的能跑通。

为什么要有这个测试：
    `task_poller._poll_doubao` 的 done 分支以前有一句错的延迟 import，
    只在**视频已经生成完、准备落盘**时才抛 ImportError。启动不报错、
    单测不沾到、跑一遍对话也不碰 —— 只有真生成视频才炸，
    而那时用户的额度已经花掉了。

    所以这里把 hub 的响应打桩（不联网、不消耗额度），直接跑这段代码，
    断言：任务变 done、file_id 有值、文件真的写进了 data/files。
"""
import asyncio
import json
import pathlib
import sys
import urllib.request
from urllib.request import build_opener, ProxyHandler

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
urllib.request.install_opener(build_opener(ProxyHandler({})))

from backend import db, task_poller  # noqa: E402
from backend.db import FILES_DIR, execute, now, query_one  # noqa: E402

db.init()

OUT_DIRS = [pathlib.Path(r"E:\doudoudoubao\output"), ROOT / "output"]
TMP_TASK_ID = "__selftest_save_path__"

ok = True


def check(name, cond, extra=""):
    global ok
    print(f"  {'✓' if cond else '✗'} {name}{(' — ' + str(extra)) if extra else ''}")
    if not cond:
        ok = False


class _Resp:
    def __init__(self, data):
        self._d = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._d


def pick_source_video():
    """挑一个真实存在的 hub 产物当素材（不修改它，只读取复制）。"""
    for d in OUT_DIRS:
        if not d.is_dir():
            continue
        hits = sorted(d.glob("*.mp4"), key=lambda p: p.stat().st_size)
        if hits:
            return hits[0]
    return None


def main():
    src = pick_source_video()
    check("找到可用的 hub 产物做素材", bool(src), src)
    if not src:
        return 1

    # 造一条 running 的豆包任务（测试专用 id，跑完删掉）
    execute("DELETE FROM tasks WHERE id=?", (TMP_TASK_ID,))
    execute(
        "INSERT INTO tasks(id,canvas_id,source_node_id,provider,provider_task_id,"
        "status,params,result,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (TMP_TASK_ID, "__test__", "__node__", "doubao", "SELFTEST01",
         "running", json.dumps({"prompt": "x"}), json.dumps({"progress": "生成中"}),
         now(), now()))

    origin = task_poller.hub_client.hub_request

    async def fake_request(method, path, **kw):
        return _Resp({"tasks": [{
            "id": "SELFTEST01", "status": "done", "video_file": src.name,
            "duration_actual": 10.0, "account_id": "acc01",
        }]})

    task_poller.hub_client.hub_request = fake_request
    try:
        row = query_one("SELECT * FROM tasks WHERE id=?", (TMP_TASK_ID,))
        asyncio.run(task_poller._poll_doubao(dict(row)))
    finally:
        task_poller.hub_client.hub_request = origin

    after = query_one("SELECT * FROM tasks WHERE id=?", (TMP_TASK_ID,))
    check("任务变成 done", after["status"] == "done", after["status"])
    check("有 file_id", bool(after["file_id"]), after["file_id"])
    check("错误信息为空", not after["error"], after["error"])
    fid = after["file_id"] or ""
    dest = FILES_DIR / f"{fid}.mp4" if fid else None
    check("视频文件真的写进了 data/files", bool(dest and dest.is_file()),
          f"{dest} {dest.stat().st_size if dest and dest.is_file() else 0} bytes")
    print(f"  提示：素材 {src.name} → file_id={fid}")

    # 清理测试数据（只删自己造的那条任务和那份拷贝）
    execute("DELETE FROM tasks WHERE id=?", (TMP_TASK_ID,))
    if fid:
        execute("DELETE FROM files WHERE id=?", (fid,))
        try:
            if dest and dest.is_file():
                dest.unlink()
        except OSError as e:
            print(f"  清理文件失败（可忽略）: {e}")
    print("  已清理测试任务与拷贝")

    print("\n结果：" + ("落盘路径正常" if ok else "落盘路径有问题"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
