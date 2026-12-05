# -*- coding: utf-8 -*-
"""跑 QA 清单里的失败脚本，逐个抓**真实失败原因**，产出 markdown 报告。

用法：
    .venv/Scripts/python.exe tests/qa_fail_reasons.py            # 跑全部
    .venv/Scripts/python.exe tests/qa_fail_reasons.py <name>     # 只跑一个

⚠️ 顺序执行（不并发）—— 每个脚本都开 chromium，并发会把机器拖死。
⚠️ 输出**写文件**而不是管道：脚本会拉起 chromium 孙进程，
   超时杀父进程后孙进程还占着管道 → communicate() 永久阻塞（老坑）。
⚠️ 会真给豆包发请求的脚本一律跳过（会扣额度 + 占账号槽位）。
"""
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
TESTS = os.path.join(ROOT, "tests")
LOGDIR = os.path.join(TESTS, "_suite_logs")
REPORT = os.path.join(TESTS, "qa_fail_reasons.md")

# 2026-10-25 QA 批跑得到的 42 个失败脚本
TARGET = """
verify_ai_dock_panel verify_align_snap verify_anchor_placement
verify_attach verify_auto_layout verify_cancel_ui verify_chat_model_panel
verify_confirm_btn verify_confirm_e2e verify_edit_feedback verify_fill_ratio
verify_full_check verify_hairline_tmp verify_needs_confirm verify_node_group
verify_node_zoom verify_open_doubao_btn verify_pct_freeze verify_popout_sync
verify_ports verify_prompt_expand verify_ref_panel
verify_ref_picker verify_ref_shelf verify_ref_token_insert verify_right_paste
verify_sidebar_toolbar verify_skill_panel verify_snap_grid verify_speed_all
verify_text_edit verify_theme_colors verify_upstream_ref
verify_video_composer_order verify_video_display_rule verify_video_empty_node
verify_video_gap verify_video_gen_overlay verify_video_pixels
verify_video_save_path verify_visual_audit
""".split()

# ⚠️ 会真提交生成任务（扣豆包额度 + 占账号槽位）→ 批跑必须跳过
SKIP_QUOTA = {
    "verify_confirm_btn.py",     # 真实确认卡流程
    "verify_confirm_e2e.py",     # 端到端真实确认
    "verify_open_doubao_btn.py",  # 真实视频
}

TIMEOUT = 240

# 判定「断言过时 / 产品 bug」用的关键词（脚本自己打印的失败文案）
STALE_HINTS = [
    "找不到", "未找到", "不存在", "期望", "应该", "assert", "AssertionError",
    "Timeout", "超时", "TargetClosed", "Page.goto", "no element",
]


def run_one(name: str):
    p = os.path.join(TESTS, name)
    logf = os.path.join(LOGDIR, name + ".log")
    t0 = time.time()
    with open(logf, "wb") as fh:
        pr = subprocess.Popen([PY, p], cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
        try:
            rc = pr.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(pr.pid)],
                               capture_output=True, timeout=30)
            except Exception:  # noqa: BLE001
                pr.kill()
            rc = -9
    dur = round(time.time() - t0, 1)
    try:
        out = open(logf, encoding="utf-8", errors="replace").read()
    except Exception:  # noqa: BLE001
        out = ""
    return rc, dur, out


def extract_reason(out: str):
    """从输出里抓第一条 ✗ 断言行 + 最后的异常行。"""
    lines = [l.rstrip() for l in out.splitlines()]
    fails = [l.strip() for l in lines if re.search(r"[✗✘xX]\s", l) and "✓" not in l]
    # 去掉「全部通过 ✓」这种收尾行
    fails = [f for f in fails if not f.endswith("✓")]
    exc = []
    for l in lines:
        if re.match(r"^\s*(AssertionError|Error|Exception|TimeoutError|playwright\.\S*Error|"
                    r"AssertionFailed|assert)\b.*", l) and l.strip():
            exc.append(l.strip())
    first = fails[0] if fails else ""
    # 有些脚本用 print('FAIL: ...') 或「❌」
    if not first:
        for l in lines:
            if "❌" in l or l.strip().startswith("FAIL"):
                first = l.strip()
                break
    return first, exc[-1] if exc else "", fails


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    names = [n for n in TARGET if not only or only in n]
    os.makedirs(LOGDIR, exist_ok=True)
    rows = []
    t_all = time.time()
    for i, n in enumerate(names, 1):
        fn = n + ".py"
        if not os.path.exists(os.path.join(TESTS, fn)):
            rows.append((fn, "MISSING", "", "脚本文件不存在", 0, []))
            print(f"?  [{i:>2}/{len(names)}] {fn} —— 文件不存在", flush=True)
            continue
        if fn in SKIP_QUOTA:
            rows.append((fn, "SKIPPED", "", "会真提交生成任务（扣豆包额度），批跑跳过", 0, []))
            print(f"⏭ [{i:>2}/{len(names)}] {fn} —— 跳过（会扣额度）", flush=True)
            continue
        print(f"… [{i:>2}/{len(names)}] {fn}", flush=True)
        rc, dur, out = run_one(fn)
        if rc == 0:
            status = "PASS"
            reason = ""
        elif rc == -9:
            status = "TIMEOUT"
            reason = f"超过 {TIMEOUT}s 被 kill"
        else:
            status = "FAIL"
            first, lastexc, _ = extract_reason(out)
            reason = first or lastexc or (out.strip().splitlines() or ["(无输出)"])[-1]
        rows.append((fn, status, reason, "", dur, []))
        mark = {"PASS": "✓", "FAIL": "✗", "TIMEOUT": "⏱", "SKIPPED": "⏭", "MISSING": "?"}[status]
        print(f"  {mark} {fn} ({dur}s) {reason[:110]}", flush=True)

    # ── 写报告 ──
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write("# 42 个失败脚本 · 逐条真实失败原因\n\n")
        fh.write(f"_生成时间：{time.strftime('%Y-%m-%d %H:%M')}　总耗时 {round((time.time()-t_all)/60,1)} 分钟_\n\n")
        n_fail = sum(1 for r in rows if r[1] == "FAIL")
        n_pass = sum(1 for r in rows if r[1] == "PASS")
        n_to = sum(1 for r in rows if r[1] == "TIMEOUT")
        n_sk = sum(1 for r in rows if r[1] == "SKIPPED")
        fh.write(f"合计 {len(rows)}：❌失败 {n_fail}　✅已通过 {n_pass}　⏱超时 {n_to}　⏭跳过 {n_sk}\n\n")
        fh.write("| 脚本 | 结果 | 耗时 | 真实失败原因 |\n| --- | --- | --- | --- |\n")
        for fn, status, reason, _, dur, _ in rows:
            r = reason.replace("|", "\\|").replace("\n", " ")[:200]
            fh.write(f"| `{fn}` | {status} | {dur}s | {r} |\n")
    print(f"\n报告已写入 {REPORT}")
    print(f"合计 {len(rows)}：失败 {n_fail} / 通过 {n_pass} / 超时 {n_to} / 跳过 {n_sk}")


if __name__ == "__main__":
    main()
