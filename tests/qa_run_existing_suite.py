# -*- coding: utf-8 -*-
"""批量跑 tests/ 下全部 verify_* / audit_* 脚本，汇总通过情况。

⚠️ 顺序执行（不并发）—— 每个脚本都会开 chromium，并发会把机器拖死。
⚠️ 每个脚本限时 180s，超时记为 TIMEOUT（不是失败，单独统计）。
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
TESTS = os.path.join(ROOT, "tests")

# 只跑正式回归脚本；临时探针（_ 开头 / diag_ / repro_ / probe_ / shot_）跳过
skip_prefix = ("_", "diag_", "repro_", "probe_", "shot_", "ui_batch", "qa_")

# ⚠️⚠️ **这些脚本会真的给豆包/外接模型发请求**（扣额度 + 占账号槽位），
#    批跑时必须跳过 —— 实测跑一次 verify_concurrent 就提交了 4 个真实视频任务，
#    把 acc02 占住好几分钟（用户 2026-10-24 报「任务卡着不是我生成的」就是这类）。
#    需要时**单独**跑，跑之前确认账号可用、并接受额度消耗。
SKIP_QUOTA = {
    "verify_concurrent.py",       # 连点 3 个视频节点真提交
    "verify_confirm_btn.py",      # 真实确认卡流程
    "verify_confirm_e2e.py",      # 端到端真实确认
    "verify_fast_ui.py",          # 真提交
    "verify_img_overlay_done.py", # 真实生图
    "verify_open_doubao_btn.py",  # 真实视频
    "verify_quarantine_fast_fail.py",  # 全员隔离时才 POST，避免竞态
    "verify_real_generation.py",  # 设计上就是真实生成
}
files = []
for p in sorted(glob.glob(os.path.join(TESTS, "*.py"))):
    n = os.path.basename(p)
    if n.startswith(skip_prefix):
        continue
    if not (n.startswith("verify_") or n.startswith("audit_")):
        continue
    if n in SKIP_QUOTA:
        continue
    files.append(p)

print(f"将运行 {len(files)} 个脚本（已跳过 {len(SKIP_QUOTA)} 个会真扣额度的）\n", flush=True)
results = []
t_all = time.time()
START_FROM = sys.argv[1] if len(sys.argv) > 1 else ""
if START_FROM:
    names = [os.path.basename(x) for x in files]
    if START_FROM in names:
        files = files[names.index(START_FROM):]
        print(f"从 {START_FROM} 续跑，剩 {len(files)} 个\n", flush=True)

LOGDIR = os.path.join(TESTS, "_suite_logs")
os.makedirs(LOGDIR, exist_ok=True)

for i, p in enumerate(files, 1):
    n = os.path.basename(p)
    t0 = time.time()
    logf = os.path.join(LOGDIR, n + ".log")
    # ⚠️ 输出**写文件**而不是用管道：脚本会拉起 chromium 子进程，
    #    超时时 subprocess 杀掉父进程、但孙进程还占着管道 → communicate() 永久阻塞
    #    （实测卡在 verify_paste.py 上，整个批跑停住）。写文件就没有这个问题。
    with open(logf, "wb") as fh:
        pr = subprocess.Popen([PY, p], cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
        try:
            rc = pr.wait(timeout=180)
        except subprocess.TimeoutExpired:
            # 杀整棵进程树（含 chromium）
            try:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(pr.pid)],
                               capture_output=True, timeout=30)
            except Exception:  # noqa: BLE001
                pr.kill()
            rc = -9
    status = "PASS" if rc == 0 else ("TIMEOUT" if rc == -9 else "FAIL")
    try:
        out = open(logf, encoding="utf-8", errors="replace").read()
    except Exception:  # noqa: BLE001
        out = ""
    dur = round(time.time() - t0, 1)
    tail = [ln for ln in out.strip().splitlines() if ln.strip()][-3:]
    results.append({"file": n, "status": status, "rc": rc, "dur": dur,
                    "tail": [t[-140:] for t in tail]})
    mark = {"PASS": "✓", "FAIL": "✗", "TIMEOUT": "⏱"}[status]
    print(f"{mark} [{i:>3}/{len(files)}] {n:<44} {dur:>6}s", flush=True)
    if status != "PASS":
        for t in tail[-2:]:
            print(f"        {t}", flush=True)

ok = [r for r in results if r["status"] == "PASS"]
fail = [r for r in results if r["status"] == "FAIL"]
to = [r for r in results if r["status"] == "TIMEOUT"]
print("\n" + "=" * 66)
print(f"共 {len(results)} 个 · 通过 {len(ok)} · 失败 {len(fail)} · 超时 {len(to)}"
      f" · 总耗时 {round(time.time() - t_all) / 60:.1f} 分钟")
if fail:
    print("\n失败清单：")
    for r in fail:
        print(f"  ✗ {r['file']}  ({r['dur']}s)")
if to:
    print("\n超时清单：")
    for r in to:
        print(f"  ⏱ {r['file']}  ({r['dur']}s)")
json.dump(results, open(os.path.join(TESTS, "qa_existing_suite.json"), "w",
                        encoding="utf-8"), ensure_ascii=False, indent=1)
