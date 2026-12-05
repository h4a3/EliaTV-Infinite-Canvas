# -*- coding: utf-8 -*-
"""把 tsx 里写死的浅色十六进制，换成 CSS 变量引用，从而支持浅/深主题切换。

配合 index.css 里 :root[data-theme="light|dark"] 的变量表。
"""
from __future__ import annotations

import sys
from pathlib import Path

SRC = Path(r"E:\EliaTV-Infinite-Canvas\frontend\src")

RULES: list[tuple[str, str]] = [
    # ---- 背景 ----
    ("bg-[#ffffff]", "bg-[var(--c-surface)]"),
    ("bg-[#f3f3f3]", "bg-[var(--c-app)]"),
    ("bg-[#f7f7f7]", "bg-[var(--c-subtle)]"),
    ("bg-[#f0f0f0]", "bg-[var(--c-surface-2)]"),
    ("bg-[#e9e9e9]", "bg-[var(--c-hover)]"),
    ("bg-[#e5e5e5]", "bg-[var(--c-border)]"),
    ("bg-[#fde7e9]", "bg-[var(--c-danger-bg)]"),
    ("bg-[#c42b1c]", "bg-[var(--c-danger)]"),
    ("bg-[#a4262c]", "bg-[var(--c-danger-hover)]"),
    ("bg-[#fff4ce]", "bg-[var(--c-warn-bg)]"),
    ("bg-[#e5f1fb]", "bg-[var(--c-info-bg)]"),
    ("bg-[#0078d4]", "bg-[var(--c-accent)]"),
    ("bg-black/8", "bg-[var(--c-fill)]"),
    ("bg-black/30", "bg-[var(--c-overlay)]"),
    ("bg-black/35", "bg-[var(--c-overlay)]"),
    # ---- 文字 ----
    ("text-[#1b1b1b]", "text-[var(--c-fg)]"),
    ("text-[#3b3b3b]", "text-[var(--c-fg-2)]"),
    ("text-[#5d5d5d]", "text-[var(--c-fg-3)]"),
    ("text-[#6e6e6e]", "text-[var(--c-fg-4)]"),
    ("text-[#8a8a8a]", "text-[var(--c-fg-5)]"),
    ("text-[#a0a0a0]", "text-[var(--c-fg-6)]"),
    ("text-[#0078d4]", "text-[var(--c-accent)]"),
    ("text-[#0a6cbd]", "text-[var(--c-accent-text)]"),
    ("text-[#c42b1c]", "text-[var(--c-danger)]"),
    ("text-[#0f7b0f]", "text-[var(--c-ok)]"),
    ("text-[#8a5300]", "text-[var(--c-warn)]"),
    ("text-white", "text-[var(--c-on-accent)]"),
    # ---- 边框 / 环 / 强调 ----
    ("border-[#e5e5e5]", "border-[var(--c-border)]"),
    ("border-[#ededed]", "border-[var(--c-border-2)]"),
    ("border-[#d6d6d6]", "border-[var(--c-border-strong)]"),
    ("border-[#bdbdbd]", "border-[var(--c-border-hover)]"),
    ("border-[#f1b8bc]", "border-[var(--c-danger-border)]"),
    ("border-[#e0c98a]", "border-[var(--c-warn-border)]"),
    ("border-[#0078d4]", "border-[var(--c-accent)]"),
    ("ring-[#0078d4]", "ring-[var(--c-accent)]"),
    ("accent-[#0078d4]", "accent-[var(--c-accent)]"),
    ("from-[#0078d4]", "from-[var(--c-accent)]"),
    ("to-[#106ebe]", "to-[var(--c-accent-hover)]"),
    # ---- 阴影 ----
    ("shadow-[0_0_4px_rgba(0,120,212,.8)]", "shadow-[var(--sh-snapline)]"),
    ("shadow-[0_8px_30px_rgba(0,0,0,.14)]", "shadow-[var(--sh-node)]"),
    # ---- JS 内联兜底色 ----
    ("'#1b1b1b'", "'var(--c-fg)'"),
]


def main() -> int:
    files = sorted(list(SRC.rglob("*.tsx")) + list(SRC.rglob("*.ts")))
    total = 0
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
            total += hits
            print(f"  {f.relative_to(SRC)}  ({hits} 处)")
    print(f"\n完成：共替换 {total} 处")
    return 0


if __name__ == "__main__":
    sys.exit(main())
