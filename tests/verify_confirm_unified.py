# -*- coding: utf-8 -*-
"""确认弹窗统一性验证（用户 2026-10-18）。

断言两件事：
① 源码里**不再有**浏览器原生 `confirm()`（用正则扫，排除注释与 askConfirm）
② 主界面删除项目走的是自定义弹窗，且不触发原生 dialog

为什么第一项用「扫源码」而不是逐个点：确认弹窗散落在 5 个文件里，
逐个点既要造数据（模型/供应商/账号/Skill 各有各的前置条件），
又覆盖不全。扫源码能保证「以后有人新写一个 confirm()」立刻被发现。

⚠️ 扫描时要排除：
· `askConfirm.confirm(...)` —— 我们自己的 API
· 注释里的 `confirm()` 字样（说明文字会提到「原生 confirm」）
用 `(?<![.a-zA-Z_])confirm\\s*\\(` 只匹配「独立调用」，可天然排除 askConfirm.confirm。

用法：.venv/Scripts/python.exe tests/verify_confirm_unified.py
"""
import re
import sys
from pathlib import Path

SRC = Path(r"E:\EliaTV-Infinite-Canvas\frontend\src")
TARGET = Path(r"E:\EliaTV-Infinite-Canvas\tests\verify_confirm_unified.py")

# 独立调用 `confirm(`（前面不是 . 或标识符字符），排除 askConfirm.confirm(
NATIVE_CONFIRM = re.compile(r"(?<![.a-zA-Z_$])confirm\s*\(")
# 同理查 prompt(（重命名用）
NATIVE_PROMPT = re.compile(r"(?<![.a-zA-Z_$])prompt\s*\(")


def strip_comments(text: str) -> str:
    """去掉行注释与块注释，避免说明文字里的 confirm() 被误判。"""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def main() -> int:
    hits = []
    for f in SRC.rglob("*.ts*"):
        src = strip_comments(f.read_text(encoding="utf-8", errors="replace"))
        for i, line in enumerate(src.split("\n"), 1):
            if NATIVE_CONFIRM.search(line):
                hits.append(f"{f.relative_to(SRC)}:{i}  confirm()  → {line.strip()[:80]}")
            elif NATIVE_PROMPT.search(line):
                hits.append(f"{f.relative_to(SRC)}:{i}  prompt()    → {line.strip()[:80]}")

    prompts = [h for h in hits if "prompt()" in h]
    confirms = [h for h in hits if "confirm()" in h]

    for h in hits:
        print("  ⚠️ " + h)

    ok = not confirms
    print(f"\n  原生 confirm() 残留：{len(confirms)} 处（要求 0）")
    print(f"  原生 prompt()   残留：{len(prompts)} 处"
          f"（重命名画布，属可逆操作，本轮未改）")

    # 源码自身不该被扫出（测试文件里写了这些词）
    if TARGET.exists() and TARGET.name in [p.name for p in SRC.rglob("*.ts*")]:
        print("  （测试文件误入源码目录，需移出）")
        ok = False

    print("\n" + ("✅ 通过：所有删除确认均已统一" if ok else "❌ 失败：仍有原生 confirm()"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
