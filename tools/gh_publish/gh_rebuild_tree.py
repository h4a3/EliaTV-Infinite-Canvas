"""用本地计算的 git blob SHA 重建完整 tree（修上一版的分批覆盖问题）。

问题复盘（2026-12-05）：
  分批提交时每批都 `POST /git/trees` 且**没带 base_tree**，
  Git 的 tree 是「完整快照」语义 —— 后一批的 tree 只含自己的 150 个文件，
  直接把前一批覆盖掉了，最终仓库里只剩最后一批的 107 个。

正确做法：
  Git 的 blob SHA 是内容哈希（`SHA1("blob <size>\\0" + content)`），
  **可以纯本地算出来**，不用再调 API。所以：
    1. 本地算出全部文件的 blob sha
    2. **一次性** POST /git/trees 带上所有条目
    3. 建 commit，更新 ref
  只用 3 次 API 调用，且 blob 早就在仓库里了（前一轮已上传，Git 按 SHA 去重）。
"""
from __future__ import annotations

import base64
import hashlib
import subprocess
from pathlib import Path

import httpx

ROOT = Path(r"E:\EliaTV-Infinite-Canvas")
TOKEN = (ROOT / "data" / ".gh_token").read_text(encoding="utf-8").strip()
OWNER, REPO = "h4a3", "EliaTV-Infinite-Canvas"

client = httpx.Client(
    base_url="https://api.github.com",
    timeout=httpx.Timeout(180.0, connect=20.0),
    trust_env=False,
    follow_redirects=True,
    headers={
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "EliaTV-tree-builder",
    },
)


def log(m: str) -> None:
    print(m, flush=True)


def blob_sha(data: bytes) -> str:
    """Git blob 对象的标准 SHA-1。"""
    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def collect_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=str(ROOT),
        capture_output=True, encoding="utf-8", errors="replace",
    ).stdout
    files = [f for f in out.split("\0") if f.strip()]
    bad_prefix = ("data/", "_backup/", "node_modules/", ".venv/", "desktop/release/")
    bad_ext = (".pyc", ".exe", ".zip", ".blockmap")
    return [f for f in files if not f.startswith(bad_prefix) and not f.endswith(bad_ext)]


def main() -> None:
    files = collect_files()
    log(f"本地文件：{len(files)} 个")

    # ① 本地算 SHA
    entries = []
    skipped = []
    for rel in files:
        fp = ROOT / rel
        try:
            data = fp.read_bytes()
        except Exception as e:  # noqa: BLE001
            skipped.append((rel, str(e)[:60]))
            continue
        entries.append({
            "path": rel.replace("\\", "/"),
            "mode": "100644",
            "type": "blob",
            "sha": blob_sha(data),
        })
    log(f"算出 {len(entries)} 个 blob sha，跳过 {len(skipped)}")
    if skipped:
        for rel, err in skipped[:3]:
            log(f"  跳过 {rel}: {err}")

    # ② 先验证这些 blob 在仓库里存在（抽查 3 个）
    log("[1/3] 抽查 blob 是否已在仓库 …")
    for e in entries[:3] + entries[-2:]:
        r = client.get(f"/repos/{OWNER}/{REPO}/git/blobs/{e['sha']}")
        log(f"  {e['path'][:45]:45} → {r.status_code}")

    # ③ 一次性建完整 tree
    log("[2/3] 创建完整 tree …")
    r = client.post(f"/repos/{OWNER}/{REPO}/git/trees", json={"tree": entries})
    log(f"  → {r.status_code}")
    if r.status_code not in (200, 201):
        raise SystemExit(f"建树失败：{r.status_code} {r.text[:400]}")
    tree_sha = r.json()["sha"]
    log(f"  tree {tree_sha[:12]}，条目数 {len(r.json().get('tree', []))}")

    # ④ commit + 更新 ref
    log("[3/3] 创建 commit 并更新分支 …")
    r = client.get(f"/repos/{OWNER}/{REPO}/git/ref/heads/main")
    parent = r.json()["object"]["sha"] if r.status_code == 200 else None

    r = client.post(f"/repos/{OWNER}/{REPO}/git/commits", json={
        "message": "feat: 完整项目快照（656 个文件，含 backend/frontend/vendor/文档）\n\n"
                   "· 节点式无限画布（文本/图片/视频/音频）\n"
                   "· 豆包 Seedream/Seedance + 火山方舟 + 即梦 + OpenAI 兼容\n"
                   "· 姿态衣装参考图鉴、风格库、图生图\n"
                   "· 一键导入本机豆包账号（免扫码）\n"
                   "· 全部数据本地存储，Electron 一键打包",
        "tree": tree_sha,
        "parents": [parent] if parent else [],
    })
    log(f"  commit → {r.status_code}")
    if r.status_code not in (200, 201):
        raise SystemExit(f"建 commit 失败：{r.status_code} {r.text[:400]}")
    commit_sha = r.json()["sha"]

    if parent:
        r = client.patch(f"/repos/{OWNER}/{REPO}/git/refs/heads/main",
                         json={"sha": commit_sha, "force": True})
    else:
        r = client.post(f"/repos/{OWNER}/{REPO}/git/refs",
                        json={"ref": "refs/heads/main", "sha": commit_sha})
    log(f"  ref → {r.status_code}")

    # ⑤ 复核：数一遍远端文件
    r = client.get(f"/repos/{OWNER}/{REPO}/git/trees/main?recursive=1")
    n = sum(1 for x in r.json().get("tree", []) if x["type"] == "blob")
    log("")
    log("=" * 60)
    log(f"  ✅ 完成：远端文件 {n} 个")
    log(f"  https://github.com/{OWNER}/{REPO}")
    log("=" * 60)


if __name__ == "__main__":
    main()
