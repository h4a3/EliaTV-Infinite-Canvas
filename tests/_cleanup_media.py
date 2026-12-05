# -*- coding: utf-8 -*-
"""按前缀清理测试素材（分批，避免撞上沙箱的批量删除配额）。

⚠️ 沙箱在「app 跑在 WorkBuddy 里」时注入 `_check_bulk_delete_guard`：
   **一个 turn 内累计删满 50 个文件** → SystemExit(1) → 整个后端进程退出。
   所以必须小批量 + 每次调用后端还活着才继续，删不完就留着（下一轮再删）。

用法：python tests/_cleanup_media.py [每批数量] [最多批次]
"""
import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8100"
urllib.request.install_opener(
    urllib.request.build_opener(urllib.request.ProxyHandler({})))

PREFIXES = ("_up_", "_r_", "_ref_", "_rp", "_corner_", "_tw_", "_c_image",
            "_c_text", "_c_video")
BATCH = int(sys.argv[1]) if len(sys.argv) > 1 else 8
MAX_ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 5


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method=method)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


def alive():
    try:
        api("GET", "/api/files")
        return True
    except Exception:
        return False


def main():
    files = api("GET", "/api/files").get("files", [])
    junk = [f for f in files if f["name"].startswith(PREFIXES)]
    mine = [f for f in junk if f["name"].startswith(("_rp", "_role"))]
    print(f"素材 {len(files)}，测试前缀 {len(junk)}，其中本轮诊断产生 {len(mine)}")
    done = 0
    for rd in range(MAX_ROUNDS):
        if not junk:
            break
        batch, junk = junk[:BATCH], junk[BATCH:]
        for f in batch:
            try:
                api("DELETE", f"/api/files/{f['id']}")
                done += 1
            except Exception as e:
                print("  删失败", f["name"], e)
                return done
            time.sleep(0.25)
        if not alive():
            print("  ⚠️ 后端已无响应（多半撞上删除配额被带走），停止")
            return done
        print(f"  第 {rd + 1} 批：已删 {done}，剩余 {len(junk)}")
        time.sleep(1.0)
    left = len([f for f in api("GET", "/api/files").get("files", [])
                if f["name"].startswith(PREFIXES)])
    print(f"本轮共删 {done}，仍剩测试素材 {left}")
    return done


if __name__ == "__main__":
    main()