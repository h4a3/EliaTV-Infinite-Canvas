# -*- coding: utf-8 -*-
"""比对「测试脚本期望的 UI 文案」和「前端源码里现在实际有的文案」。

用法：
    .venv/Scripts/python.exe tests/qa_label_diff.py            # 处理 qa_fail_reasons.md 里的失败项
    .venv/Scripts/python.exe tests/qa_label_diff.py <关键词>   # 只查含该关键词的

背景：2026-10-25 QA 批跑 42 个失败脚本，抽样的 5 个全是**断言过时** ——
测试脚本找的是旧文案（「整理画布」/「左对齐」/ 某个 placeholder），
UI 早就改成新文案了。这个脚本把「脚本期望的文案」抠出来，
到 `frontend/src` 里 grep，告诉你**它现在到底叫什么**。
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONT = os.path.join(ROOT, "frontend", "src")
TESTS = os.path.join(ROOT, "tests")

# 脚本里常见的「UI 文案」取法
PATTERNS = [
    re.compile(r"""get_by_text\(\s*['"]([^'"]{2,20})['"]"""),
    re.compile(r"""get_by_placeholder\(\s*['"]([^'"]{2,30})['"]"""),
    re.compile(r"""get_by_title\(\s*['"]([^'"]{2,30})['"]"""),
    re.compile(r"""placeholder\*?=\s*['"]([^'"]{2,30})['"]"""),
    re.compile(r"""(?:assert|if)\s+.*?找不到['"]?([一-龥A-Za-z0-9 ()（）·/-]{2,18})['"]?"""),
    re.compile(r"""['"]([一-龥][一-龥A-Za-z0-9 ()（）·/-]{2,18})['"]"""),
]

# 明显不是 UI 文案的（代码/路径/关键字）
NOISE = re.compile(r"^(http|https|/api|E:|E:\\\\|def |class |import |from |True|False|None|"
                    r"[a-z_]+\(|\{|\}|\[|\]|SELECT|INSERT|UPDATE|DELETE|"
                    r"id=|type=|data-|cv-|node-|react-flow|rgba?|#[0-9a-fA-F]{3,8}$|"
                    r"[\w.]+\.(py|ts|tsx|json|css|md)$|[\w-]+@[\w.]+$)")

STOP = {"画布", "节点", "视频", "图片", "文本", "测试", "通过", "失败", "全部", "没有", "找不到",
        "不存在", "应该", "期望", "结果", "错误", "警告", "成功", "开始", "结束", "使用",
        "确定", "取消", "创建", "删除", "保存", "关闭", "打开", "选择", "输入", "输出"}


def front_text() -> str:
    buf = []
    for root, dirs, files in os.walk(FRONT):
        dirs[:] = [d for d in dirs if d not in ("node_modules", "dist")]
        for fn in files:
            if not fn.endswith((".tsx", ".ts", ".css")):
                continue
            try:
                buf.append(open(os.path.join(root, fn), encoding="utf-8").read())
            except Exception:  # noqa: BLE001
                pass
    return "\n".join(buf)


def labels_of(script_path: str):
    try:
        src = open(script_path, encoding="utf-8", errors="replace").read()
    except Exception:  # noqa: BLE001
        return []
    out = []
    for pat in PATTERNS:
        for m in pat.finditer(src):
            s = m.group(1).strip()
            if not s or len(s) < 2 or NOISE.match(s) or s in STOP:
                continue
            if s not in out:
                out.append(s)
    return out


def main():
    kw = sys.argv[1] if len(sys.argv) > 1 else ""
    text = front_text()
    scripts = sorted(
        f for f in os.listdir(TESTS)
        if f.startswith("verify_") and f.endswith(".py")
    )
    for fn in scripts:
        if kw and kw not in fn:
            continue
        p = os.path.join(TESTS, fn)
        labels = labels_of(p)
        missing = [l for l in labels if l not in text]
        if not missing:
            continue
        print(f"\n【{fn}】前端源码里**找不到**的文案：")
        for l in missing:
            # 找找有没有近似的新文案（含相同 2 字以上的公共词）
            cands = set()
            for m in re.finditer(r"['\"`]([^'\"`\n]{2,18})['\"`]", text):
                c = m.group(1)
                if len(set(l) & set(c)) >= max(2, len(set(l)) - 1) and any(ch in c for ch in l):
                    cands.add(c)
            cands = sorted(cands, key=len)[:5]
            print(f"   - 「{l}」" + (f"  → 疑似新文案: {cands}" if cands else ""))


if __name__ == "__main__":
    main()
