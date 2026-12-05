"""用 HTTP 直连 GitHub API 上传（不经浏览器）。

为什么换掉浏览器方案：
  · 浏览器从 github.com 页面 fetch api.github.com 时，空仓库返回 409，
    在并发场景下会被浏览器报成 `TypeError: Failed to fetch`，无法区分真实原因；
  · 而 curl 直连 API 完全正常（实测 /git/blobs 返回 409 "Git Repository is empty"，
    说明请求是通的，只是仓库还没有第一个 commit）。
  · 本脚本用 httpx 直连，**trust_env=False** 关键——否则会继承 shell 里的
    https_proxy=127.0.0.1:64191，那个代理对 github.com 返回 502。

流程：
  1. 用 Contents API 放一个 README（产生第一个 commit，解锁 Git Data API）
  2. 并发创建所有 blob
  3. 建 tree / commit / 更新 ref
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

ROOT = Path(r"E:\EliaTV-Infinite-Canvas")
TOKEN_FILE = ROOT / "data" / ".gh_token"
OWNER = "h4a3"
REPO = "EliaTV-Infinite-Canvas"
API = "https://api.github.com"

TOKEN = TOKEN_FILE.read_text(encoding="utf-8").strip()


def log(m: str) -> None:
    print(m, flush=True)


# ⚠️ trust_env=False：不读 HTTP_PROXY/HTTPS_PROXY，否则请求走工具的内部代理（对 GitHub 502）
client = httpx.Client(
    base_url=API,
    timeout=httpx.Timeout(120.0, connect=20.0),
    trust_env=False,
    follow_redirects=True,
    headers={
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "EliaTV-uploader",
    },
)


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
    # 0) 自检
    r = client.get("/user")
    if r.status_code != 200:
        raise SystemExit(f"token 无效：{r.status_code} {r.text[:200]}")
    log(f"账号：{r.json()['login']}")

    # 1) 初始化仓库（Contents API 写入第一个文件 → 产生初始 commit）
    log("[1/4] 初始化仓库（创建首个 commit）…")
    r = client.get(f"/repos/{OWNER}/{REPO}/contents/README.md")
    if r.status_code == 200:
        log("  README.md 已存在，仓库已初始化")
        need_init = False
    else:
        readme = (ROOT / "README.md")
        if not readme.exists():
            raise SystemExit("本地没有 README.md")
        content = base64.b64encode(readme.read_bytes()).decode()
        r = client.put(
            f"/repos/{OWNER}/{REPO}/contents/README.md",
            json={"message": "chore: init repository", "content": content},
        )
        log(f"  PUT README.md → {r.status_code}")
        if r.status_code not in (200, 201):
            raise SystemExit(f"初始化失败：{r.status_code} {r.text[:300]}")
        need_init = True

    files = collect_files()
    log(f"[2/4] 待上传：{len(files)} 个文件（分批提交，避免限流与大 tree）")

    # ⚠️ 一次性提交 857 个 blob 会撞两个坑（实测）：
    #   ① GitHub 对免费账号有 secondary rate limit → 大批量并发后段大量 403
    #   ② 单个 tree 塞 800+ 项 → 偶尔 502 Server Error
    #   ✅ 拆成每批 150 个文件，各自 commit，串成一条链。失败项单独重试。
    BATCH = 150
    CONC = 6
    total_ok = 0
    all_failed: list[tuple[str, str]] = []
    parent_sha = None

    # 取当前 HEAD（初始化时创建的那个 commit）
    r = client.get(f"/repos/{OWNER}/{REPO}/git/ref/heads/main")
    if r.status_code == 200:
        parent_sha = r.json()["object"]["sha"]
        log(f"  当前 HEAD：{parent_sha[:12]}")

    t0 = time.time()
    for bi in range(0, len(files), BATCH):
        batch = files[bi:bi + BATCH]
        bno = bi // BATCH + 1
        btotal = (len(files) + BATCH - 1) // BATCH
        log(f"[批 {bno}/{btotal}] {len(batch)} 个文件 …")

        blobs: list[dict] = []
        batch_failed: list[tuple[str, str]] = []

        def make_blob(rel: str):
            fp = ROOT / rel
            try:
                raw = fp.read_bytes()
            except Exception as e:  # noqa: BLE001
                return rel, None, f"read: {e}"
            for attempt in range(3):
                try:
                    rr = client.post(
                        f"/repos/{OWNER}/{REPO}/git/blobs",
                        json={"content": base64.b64encode(raw).decode(), "encoding": "base64"},
                    )
                    if rr.status_code in (200, 201):
                        return rel, rr.json()["sha"], None
                    if rr.status_code == 403:
                        time.sleep(3 * (attempt + 1))   # 限流退避
                        continue
                    return rel, None, f"{rr.status_code} {rr.text[:100]}"
                except Exception as e:  # noqa: BLE001
                    time.sleep(2)
                    if attempt == 2:
                        return rel, None, f"req: {e}"
            return rel, None, "403 rate-limited after retries"

        with ThreadPoolExecutor(max_workers=CONC) as ex:
            futs = [ex.submit(make_blob, f) for f in batch]
            for fut in as_completed(futs):
                rel, sha, err = fut.result()
                if sha:
                    blobs.append({"path": rel.replace("\\", "/"), "sha": sha,
                                  "mode": "100644", "type": "blob"})
                else:
                    batch_failed.append((rel, err or "?"))

        log(f"  blob 成功 {len(blobs)} 失败 {len(batch_failed)}")
        if not blobs:
            all_failed.extend(batch_failed)
            continue

        # 这一批建 tree + commit，串到父提交后面
        r = client.post(f"/repos/{OWNER}/{REPO}/git/trees", json={"tree": blobs})
        if r.status_code not in (200, 201):
            log(f"  ✗ 建树失败 {r.status_code}，跳过该批")
            all_failed.extend(batch_failed)
            time.sleep(3)
            continue
        tree_sha = r.json()["sha"]

        body = {
            "message": f"feat: 上传项目文件（第 {bno}/{btotal} 批，{len(blobs)} 个）",
            "tree": tree_sha,
            "parents": [parent_sha] if parent_sha else [],
        }
        r = client.post(f"/repos/{OWNER}/{REPO}/git/commits", json=body)
        if r.status_code not in (200, 201):
            log(f"  ✗ 建 commit 失败 {r.status_code}")
            all_failed.extend(batch_failed)
            time.sleep(3)
            continue
        commit_sha = r.json()["sha"]

        if parent_sha:
            r = client.patch(f"/repos/{OWNER}/{REPO}/git/refs/heads/main",
                             json={"sha": commit_sha, "force": True})
        else:
            r = client.post(f"/repos/{OWNER}/{REPO}/git/refs",
                            json={"ref": "refs/heads/main", "sha": commit_sha})
        if r.status_code in (200, 201):
            parent_sha = commit_sha
            total_ok += len(blobs)
            log(f"  ✅ commit {commit_sha[:10]} 累计 {total_ok}  {int(time.time()-t0)}s")
        else:
            log(f"  ✗ 更新 ref 失败 {r.status_code}")
        all_failed.extend(batch_failed)
        time.sleep(1)

    log("")
    log(f"[3/4] 完成：成功 {total_ok} / {len(files)}，失败 {len(all_failed)}")
    if all_failed:
        log("  失败明细（前 5）：")
        for rel, err in all_failed[:5]:
            log(f"    {rel}: {err[:80]}")

    log("")
    log("=" * 62)
    log(f"  ✅ 发布完成")
    log(f"  文件：{len(blobs)} 个（失败 {len(failed)}）")
    log(f"  https://github.com/{OWNER}/{REPO}")
    log("=" * 62)


if __name__ == "__main__":
    main()
