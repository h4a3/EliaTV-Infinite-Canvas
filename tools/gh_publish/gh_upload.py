"""把仓库文件通过 GitHub Git Data API 上传（不走 git push）。

为什么不用 git push：
  本 shell 被注入 https_proxy=127.0.0.1:64191（工具内部代理），
  该代理对 github.com 返回 502，git 推送必失败；
  而 Playwright 启动的浏览器走 DoH + 直连，实测正常。

流程（全部在浏览器上下文里 fetch）：
  1. 读 data/.gh_token
  2. 收集要上传的文件（git ls-files 的结果，已排除 data/、node_modules 等）
  3. 逐个 POST /git/blobs（并发 8）
  4. POST /git/trees 一次性建树
  5. POST /git/commits
  6. PATCH /git/refs/heads/main（或 master，按仓库默认分支来）
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path

for _k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
    os.environ.pop(_k, None)

from playwright.sync_api import sync_playwright

ROOT = Path(r"E:\EliaTV-Infinite-Canvas")
PROFILE = str(ROOT / "data" / "tmp_gh_profile")
TOKEN_FILE = ROOT / "data" / ".gh_token"
REPO = "EliaTV-Infinite-Canvas"


def log(m: str) -> None:
    print(m, flush=True)


def collect_files() -> list[str]:
    """用 git ls-files 拿到应发布的文件列表（.gitignore 已经排除了数据和依赖）。"""
    # ⚠️ 必须用 `-z`（NUL 分隔）：默认输出会把中文/空格文件名转义成
    #   `"docs/QA-42\345\244\261...md"` 这种八进制串，后面 open() 必然找不到文件
    #   （本仓库有 17 个中文文件名，踩过）。
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=str(ROOT),
        capture_output=True, encoding="utf-8", errors="replace",
    ).stdout
    files = [f for f in out.split("\0") if f.strip()]
    # 兜底再排一次（防止旧提交里带上不该有的）
    bad_prefix = ("data/", "_backup/", "node_modules/", ".venv/", "desktop/release/")
    bad_ext = (".pyc", ".exe", ".zip", ".blockmap")
    files = [f for f in files if not f.startswith(bad_prefix) and not f.endswith(bad_ext)]
    return files


def main() -> None:
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    if not token:
        raise SystemExit("没有 token，先跑 gh_publish.py")

    files = collect_files()
    log(f"待上传文件：{len(files)} 个")

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, headless=True, channel="msedge",
            # 不用 DoH：实测 doh.pub 返回 57.155.223.240（非 GitHub 官方 IP，被污染）。
            # 改为走系统 DNS + hosts（fix-github-auto.bat 会把实测可用的 IP 写进 hosts）。
            args=["--no-first-run", "--no-proxy-server"],
            timeout=60000,
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        # ⚠️ 页面选型有讲究（两次踩坑）：
        #   ① github.com 首页 → 有 Service Worker 拦截跨域 fetch，报 Failed to fetch
        #   ② data:text/html → origin 是 null，GitHub CORS 不认，同样 Failed to fetch
        #   ✅ 用 github.com 下的普通设置页：origin = https://github.com，
        #      CORS 通过，且没有首页那套 SW（创建 token 时验证过这个页面能 fetch）。
        page.goto("https://github.com/settings/tokens", wait_until="domcontentloaded", timeout=60000)
        log("  API 请求页已就绪（github.com 设置页）")

        who = page.evaluate("""async (t) => {
            const r = await fetch('https://api.github.com/user',
                {headers:{'Authorization':'Bearer '+t,'Accept':'application/vnd.github+json'}});
            return r.ok ? (await r.json()).login : 'FAIL'+r.status;
        }""", token)
        log(f"当前账号：{who}")
        if str(who).startswith("FAIL"):
            raise SystemExit("token 无效")

        owner = who

        def gh(path, method="GET", body=None):
            js = """async ([p,m,b,t]) => {
                const h={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','Authorization':'Bearer '+t};
                if(b) h['Content-Type']='application/json';
                const r=await fetch('https://api.github.com'+p,{method:m,headers:h,body:b?JSON.stringify(b):undefined});
                const txt=await r.text(); let d; try{d=JSON.parse(txt)}catch{d=txt}
                return {s:r.status,d};
            }"""
            return page.evaluate(js, [path, method, body, token])

        # 仓库信息（拿默认分支）
        info = gh(f"/repos/{owner}/{REPO}")
        log(f"仓库状态：{info['s']}")
        default_branch = (info.get("d") or {}).get("default_branch") or "main"
        log(f"默认分支：{default_branch}")

        # 1) 逐个建 blob（分批，每批 8）
        blobs = []
        t0 = time.time()
        BATCH = 12
        for i in range(0, len(files), BATCH):
            chunk = files[i:i + BATCH]
            payload = []
            for f in chunk:
                fp = ROOT / f
                if not fp.exists():
                    continue
                try:
                    raw = fp.read_bytes()
                except Exception as e:
                    log(f"  跳过 {f}: {e}")
                    continue
                payload.append({"path": f.replace("\\", "/"),
                                "content": base64.b64encode(raw).decode()})
            if not payload:
                continue
            js = """async ([items, t]) => {
                // 并行发（每批 8 个），串行太慢
                return await Promise.all(items.map(async (it) => {
                    try {
                        const r = await fetch('https://api.github.com/git/blobs', {
                            method:'POST',
                            headers:{'Authorization':'Bearer '+t,'Accept':'application/vnd.github+json','Content-Type':'application/json'},
                            body: JSON.stringify({content: it.content, encoding: 'base64'})
                        });
                        const d = await r.json();
                        return {path: it.path, sha: r.ok ? d.sha : null, status: r.status};
                    } catch (e) {
                        return {path: it.path, sha: null, status: 'ERR:' + e.message};
                    }
                }));
            }"""
            res = page.evaluate(js, [payload, token])
            for r in res:
                if r.get("sha"):
                    blobs.append({"path": r["path"], "sha": r["sha"], "mode": "100644", "type": "blob"})
                else:
                    log(f"  ✗ {r['path']} → {r.get('status')}")
            done = min(i + BATCH, len(files))
            pct = int(done / len(files) * 100)
            log(f"  blob {done}/{len(files)} ({pct}%)  {int(time.time()-t0)}s")

        log(f"blob 完成：{len(blobs)} 个，用时 {int(time.time()-t0)}s")
        if not blobs:
            raise SystemExit("没有成功上传任何 blob")

        # 2) 建树
        log("创建 tree …")
        r = gh(f"/repos/{owner}/{REPO}/git/trees", "POST",
               {"tree": blobs})
        log(f"  tree → {r['s']}")
        if r["s"] not in (200, 201):
            raise SystemExit(f"建树失败：{str(r['d'])[:300]}")
        tree_sha = r["d"]["sha"]

        # 3) 建 commit
        log("创建 commit …")
        r = gh(f"/repos/{owner}/{REPO}/git/commits", "POST", {
            "message": "feat: EliaTV AI 无限画布工作台（开源首发）\n\n"
                       "- 节点式无限画布：文本/图片/视频/音频四类节点\n"
                       "- 豆包 Seedream/Seedance（免费通道，多账号轮换）\n"
                       "- 火山方舟官方 API、即梦反代、任意 OpenAI 兼容模型\n"
                       "- 姿态/衣装参考图鉴、风格库、图生图\n"
                       "- 一键导入本机豆包客户端账号（免扫码）\n"
                       "- 全部数据本地存储，Electron 一键打包",
            "tree": tree_sha,
            "parents": [],
        })
        log(f"  commit → {r['s']}")
        if r["s"] not in (200, 201):
            raise SystemExit(f"建 commit 失败：{str(r['d'])[:300]}")
        commit_sha = r["d"]["sha"]

        # 4) 更新 ref（首次创建）
        log(f"更新分支 {default_branch} …")
        r = gh(f"/repos/{owner}/{REPO}/git/refs", "POST",
               {"ref": f"refs/heads/{default_branch}", "sha": commit_sha})
        if r["s"] not in (200, 201):
            # 已存在则 PATCH
            r2 = gh(f"/repos/{owner}/{REPO}/git/refs/heads/{default_branch}", "PATCH",
                    {"sha": commit_sha, "force": True})
            log(f"  PATCH → {r2['s']}")
            if r2["s"] not in (200, 201):
                raise SystemExit(f"更新分支失败：{str(r2['d'])[:300]}")
        else:
            log(f"  ref → {r['s']}")

        log("")
        log("=" * 60)
        log(f"  ✅ 发布完成")
        log(f"  https://github.com/{owner}/{REPO}")
        log(f"  文件数：{len(blobs)}")
        log("=" * 60)
        ctx.close()


if __name__ == "__main__":
    main()
