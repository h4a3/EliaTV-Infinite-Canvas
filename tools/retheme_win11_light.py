# -*- coding: utf-8 -*-
"""把前端整体配色从「深色 + 紫色」换成 Windows 11 浅色默认（白/浅灰 + #0078D4 蓝）。

- 先备份 frontend/src 到 tools/backup/frontend_src_dark_<date>/
- 再做有序替换（长/具体 token 在前，避免前缀误伤）
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(r"E:\EliaTV-Infinite-Canvas")
SRC = ROOT / "frontend" / "src"
BK = ROOT / "tools" / "backup" / "frontend_src_dark_20261011"

# ---- 有序映射：先具体（带透明度/后缀），后通用 ----
RULES: list[tuple[str, str]] = [
    # ===== rgba / 主题开关 / 特殊值 =====
    ("color-scheme: dark", "color-scheme: light"),
    ('colorMode="dark"', 'colorMode="light"'),
    ("rgba(139,124,255,.25)", "rgba(0,120,212,.25)"),
    ("rgba(139,124,255,.8)", "rgba(0,120,212,.8)"),
    ("rgba(10,11,16,.7)", "rgba(255,255,255,.65)"),
    ("rgba(0,0,0,.4)", "rgba(0,0,0,.12)"),
    ("rgba(0,0,0,.35)", "rgba(0,0,0,.10)"),
    ("rgba(0,0,0,.5)", "rgba(0,0,0,.16)"),
    ("rgba(0,0,0,.45)", "rgba(0,0,0,.14)"),

    # ===== Tailwind：带透明度的先替换 =====
    ("border-zinc-800/80", "border-[#e5e5e5]"),
    ("border-zinc-800/40", "border-[#ededed]"),
    ("text-amber-400/90", "text-[#8a5300]/90"),
    ("text-amber-400/80", "text-[#8a5300]/80"),
    ("bg-red-950/60", "bg-[#fde7e9]"),
    ("bg-red-950/50", "bg-[#fde7e9]"),
    ("bg-red-950/40", "bg-[#fde7e9]"),
    ("border-red-900/50", "border-[#f1b8bc]"),
    ("bg-violet-600/80", "bg-[#0078d4]"),
    ("bg-violet-500/15", "bg-[#e5f1fb]"),
    ("bg-violet-500/10", "bg-[#e5f1fb]"),
    ("bg-violet-400/90", "bg-[#0078d4]/80"),
    ("border-violet-500/50", "border-[#0078d4]/40"),
    ("bg-sky-500/15", "bg-[#e5f1fb]"),
    ("bg-sky-500/10", "bg-[#e5f1fb]"),
    ("bg-amber-950/40", "bg-[#fff4ce]"),
    ("bg-amber-500/15", "bg-[#fff4ce]"),
    ("bg-amber-500/5", "bg-[#fff4ce]/60"),
    ("border-amber-500/20", "border-[#e0c98a]"),
    ("bg-zinc-500/15", "bg-black/8"),
    ("bg-black/60", "bg-black/30"),
    ("bg-black/40", "bg-black/35"),

    # ===== Tailwind：纯色类 =====
    ("text-zinc-100", "text-[#1b1b1b]"),
    ("text-zinc-200", "text-[#1b1b1b]"),
    ("text-zinc-300", "text-[#3b3b3b]"),
    ("text-zinc-400", "text-[#5d5d5d]"),
    ("text-zinc-500", "text-[#6e6e6e]"),
    ("text-zinc-600", "text-[#8a8a8a]"),
    ("text-zinc-700", "text-[#a0a0a0]"),
    ("border-zinc-800", "border-[#e5e5e5]"),
    ("border-zinc-700", "border-[#d6d6d6]"),
    ("bg-zinc-800", "bg-[#e5e5e5]"),
    ("text-violet-400", "text-[#0078d4]"),
    ("text-violet-300", "text-[#0a6cbd]"),
    ("ring-violet-500", "ring-[#0078d4]"),
    ("from-violet-400", "from-[#0078d4]"),
    ("to-indigo-400", "to-[#106ebe]"),
    ("text-sky-400", "text-[#0078d4]"),
    ("text-sky-300", "text-[#0a6cbd]"),
    ("text-emerald-400", "text-[#0f7b0f]"),
    ("text-emerald-300", "text-[#0f7b0f]"),
    ("text-red-400", "text-[#c42b1c]"),
    ("text-red-300", "text-[#c42b1c]"),
    ("bg-red-950", "bg-[#c42b1c]"),
    ("bg-red-900", "bg-[#a4262c]"),
    ("text-amber-400", "text-[#8a5300]"),
    ("text-amber-300", "text-[#8a5300]"),
    ("accent-amber-400", "accent-[#0078d4]"),

    # ===== 十六进制（长串先，避免 #101219 / #10131b 之类互相误伤无风险，但保持一致） =====
    ("#0b0c10", "#f3f3f3"),   # 应用底色
    ("#101219", "#f3f3f3"),   # 左栏 / 侧栏
    ("#10131b", "#ffffff"),   # 输入框
    ("#12141c", "#f7f7f7"),   # 信息条 / minimap
    ("#14161e", "#ffffff"),   # 弹窗 / 卡片
    ("#161923", "#ffffff"),   # 节点 / 弹层
    ("#1a1d28", "#f0f0f0"),   # 悬浮 / 次级按钮
    ("#1e2230", "#eaeaea"),   # 控件 hover
    ("#232736", "#e9e9e9"),   # hover 背景
    ("#232734", "#e5e5e5"),   # 分隔线
    ("#242836", "#d0d0d0"),   # 画布点阵
    ("#2a2e3a", "#d6d6d6"),   # 边框
    ("#2c3040", "#c8c8c8"),   # 滚动条
    ("#3a3f52", "#d6d6d6"),   # 连接点
    ("#3a4052", "#bdbdbd"),   # hover 边框
    ("#3d1f27", "#fde7e9"),   # 危险 hover 背景
    ("#4a4f63", "#c0c0c0"),   # 连线
    ("#8b7cff", "#0078d4"),   # 强调色
    ("#7c6cff", "#0078d4"),   # 主按钮渐变起
    ("#6a5ae8", "#106ebe"),   # 主按钮渐变止
    ("#8f94ab", "#6e6e6e"),   # 节点标题文字
    ("#9aa0b8", "#5d5d5d"),   # 工具栏图标
    ("#a9adc0", "#5d5d5d"),   # 控件图标
    ("#d8dbe8", "#1b1b1b"),   # 按钮文字
    ("#e4e6ee", "#1b1b1b"),   # 主文字
    ("#f38ba8", "#c42b1c"),   # 危险色
]


def main() -> int:
    if not SRC.is_dir():
        print("SRC 不存在:", SRC)
        return 1
    if not BK.exists():
        shutil.copytree(SRC, BK)
        print("已备份 ->", BK)
    else:
        print("备份已存在，跳过:", BK)

    files = sorted(list(SRC.rglob("*.tsx")) + list(SRC.rglob("*.ts")) + list(SRC.rglob("*.css")))
    total = 0
    changed_files = 0
    for f in files:
        text = f.read_text(encoding="utf-8")
        orig = text
        hits = 0
        for old, new in RULES:
            n = text.count(old)
            if n:
                text = text.replace(old, new)
                hits += n
        if text != orig:
            f.write_text(text, encoding="utf-8")
            changed_files += 1
            total += hits
            print(f"  {f.relative_to(SRC)}  ({hits} 处)")
    print(f"\n完成：{changed_files} 个文件，共替换 {total} 处")
    return 0


if __name__ == "__main__":
    sys.exit(main())
