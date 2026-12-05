# -*- coding: utf-8 -*-
"""测量豆包视频的**真实生成时长**（用于校准进度条预估）。

用法：
    .venv/Scripts/python.exe tests/measure_gen_duration.py
    .venv/Scripts/python.exe tests/measure_gen_duration.py /tmp/backend_xxx.log

读后端日志里的完成行：
    任务 xxxx 完成 ✅ 保存至 output/xxx.mp4（5.0 MB，**生成耗时 137 秒 / 总耗时 152 秒**）

  · 生成耗时 = 豆包**真的开始生成** → 拿到视频  ← 进度条该模拟的就是这个
  · 总耗时   = 任务创建 → 拿到视频（含排队、等你确认）

⚠️ 只统计**成功**的任务；失败/取消没有「生成耗时」行。
⚠️ 进度条的 estimateSec 建议取这些样本的**中位数**（不要取最大值，
   否则大多数情况下进度条会走得很慢、看着像卡住）。
"""
import re
import sys
from pathlib import Path
from statistics import median

PAT = re.compile(r"任务\s+([0-9a-f]{6,})\s+完成.*?生成耗时\s+(\d+)\s*秒\s*/\s*总耗时\s+(\d+)\s*秒")


def scan(paths):
    rows = []
    for p in paths:
        try:
            text = Path(p).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in PAT.finditer(text):
            rows.append({"file": Path(p).name, "task": m.group(1),
                         "gen": int(m.group(2)), "total": int(m.group(3))})
    return rows


def main():
    if len(sys.argv) > 1:
        paths = sys.argv[1:]
    else:
        # ⚠️ Windows 上 Python 的 `/tmp` 是 `C://tmp`，而 Git Bash 的 `/tmp` 是
        #    `%TEMP%`（C://Users//xxx//AppData//Local//Temp）→ 两处都要看。
        import tempfile
        dirs = [Path(tempfile.gettempdir()), Path("C:/tmp"), Path(".")]
        found = []
        for d in dirs:
            try:
                found += list(d.glob("backend_*.log"))
            except Exception:
                pass
        found.sort(key=lambda x: x.stat().st_mtime, reverse=True)
        paths = [str(p) for p in found[:8]]
    rows = scan(paths)
    if not rows:
        print("没找到「生成耗时」记录。")
        print("可能原因：① 还没有成功的视频；② 日志是改动前跑出来的（旧格式没有这个字段）。")
        print("看过的文件：", ", ".join(Path(p).name for p in paths) or "(无)")
        return

    print(f"{'任务':<12}{'生成耗时':>10}{'总耗时':>10}   来源")
    print("-" * 52)
    for r in rows:
        print(f"{r['task']:<12}{r['gen']:>8} 秒{r['total']:>8} 秒   {r['file']}")

    gens = [r["gen"] for r in rows]
    print("\n" + "=" * 52)
    print(f"样本数 {len(gens)}")
    print(f"  最短 {min(gens)} 秒 / 中位数 {int(median(gens))} 秒 / 最长 {max(gens)} 秒")
    print(f"\n建议把进度条预估改成：**{int(median(gens))} 秒**（中位数）")
    print("  · 太小 → 几十秒就冲顶，然后长时间停在 96%（用户以为卡死）")
    print("  · 太大 → 明明快好了进度才一半（用户以为很慢）")


main()
