"""增量更新：只把「本地有改动/新增」的文件推到 GitHub（用 base_tree 增量）。

为什么不用全量重建：
  856 个文件已经在仓库里了，为了加 4 张截图重传一遍要 2 分钟且容易撞限流。
  Git Data API 的 `POST /git/trees` 支持 `base_tree` 参数：
    在**现有 tree 的基础上**只替换/新增指定的几项 → 一次 commit 完成。
  ⚠️ 上一版踩的坑正是没带 base_tree，导致每批 tree 覆盖前一批。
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
    timeout=httpx.Timeout(120.0, connect=20.0),
    trust_env=False,
    headers={
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "EliaTV-incremental",
    },
)


def log(m: str) -> None:
    print(m, flush=True)


def blob_sha(data: bytes) -> str:
    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def changed_files() -> list[str]:
    """本地相对 HEAD 有新增/修改的文件（A/M）。"""
    # 取「最近一次提交」涉及的文件（因为本地已经 commit 过，status 是干净的）
    out = subprocess.run(
        ["git", "diff", "--name-only", "HEAD~1", "HEAD"], cwd=str(ROOT),
        capture_output=True, encoding="utf-8", errors="replace",
    ).stdout
    # 同时捕捉「已删除」的文件（git diff 默认不显示删除？其实会显示路径）
    out2 = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=D", "HEAD~1", "HEAD"], cwd=str(ROOT),
        capture_output=True, encoding="utf-8", errors="replace",
    ).stdout
    deleted = [l.strip() for l in out2.splitlines() if l.strip()]
    files = [l.strip() for l in out.splitlines() if l.strip()]
    return sorted(set(files) | set(deleted))


def main() -> None:
    files = changed_files()
    log(f"待更新：{len(files)} 个")
    for f in files:
        log(f"  {f}")

    # 1) 上传 blob
    entries = []
    for rel in files:
        fp = ROOT / rel
        # 文件在本地已删除 → 在 tree 里标记 sha=None 即可从仓库移除
        if not fp.exists():
            entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": None})
            log(f"  🗑️ 删除 {rel}")
            continue
        data = fp.read_bytes()
        sha = blob_sha(data)
        # 先查是否已存在（避免重复上传）
        r = client.get(f"/repos/{OWNER}/{REPO}/git/blobs/{sha}")
        if r.status_code == 200:
            log(f"  ♻️ blob 已存在 {rel}")
        else:
            r = client.post(f"/repos/{OWNER}/{REPO}/git/blobs",
                            json={"content": base64.b64encode(data).decode(), "encoding": "base64"})
            if r.status_code not in (200, 201):
                log(f"  ✗ {rel} 上传失败 {r.status_code} {r.text[:120]}")
                continue
            log(f"  ✅ {rel} ({len(data)//1024} KB)")
        entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": sha})

    if not entries:
        raise SystemExit("没有可更新的文件")

    # 2) 取当前 HEAD 的 tree 作为 base
    r = client.get(f"/repos/{OWNER}/{REPO}/git/ref/heads/main")
    head_sha = r.json()["object"]["sha"]
    r = client.get(f"/repos/{OWNER}/{REPO}/git/commits/{head_sha}")
    base_tree = r.json()["tree"]["sha"]
    log(f"[2/4] 当前 HEAD {head_sha[:10]}，base_tree {base_tree[:10]}")

    # 3) 带 base_tree 建新 tree（只替换这几项）
    r = client.post(f"/repos/{OWNER}/{REPO}/git/trees",
                    json={"base_tree": base_tree, "tree": entries})
    log(f"[3/4] 建 tree → {r.status_code}")
    if r.status_code not in (200, 201):
        raise SystemExit(f"建树失败：{r.status_code} {r.text[:300]}")
    new_tree = r.json()["sha"]

    # 4) commit + 更新 ref
    r = client.post(f"/repos/{OWNER}/{REPO}/git/commits", json={
        "message": "docs: 补充界面截图（主界面 / 画布编辑器 / 风格库 / 参考图鉴）",
        "tree": new_tree,
        "parents": [head_sha],
    })
    if r.status_code not in (200, 201):
        raise SystemExit(f"commit 失败：{r.status_code} {r.text[:300]}")
    new_commit = r.json()["sha"]

    r = client.patch(f"/repos/{OWNER}/{REPO}/git/refs/heads/main",
                     json={"sha": new_commit, "force": True})
    log(f"[4/4] 更新 ref → {r.status_code}")

    # 5) 复核
    r = client.get(f"/repos/{OWNER}/{REPO}/git/trees/main?recursive=1")
    all_files = [x["path"] for x in r.json()["tree"] if x["type"] == "blob"]
    shots = [f for f in all_files if f.startswith("docs/screenshots/")]
    log("")
    log("=" * 58)
    log(f"  ✅ 完成：仓库共 {len(all_files)} 个文件，其中截图 {len(shots)} 张")
    for s in shots:
        log(f"    {s}")
    log(f"  https://github.com/{OWNER}/{REPO}")
    log("=" * 58)


if __name__ == "__main__":
    main()
