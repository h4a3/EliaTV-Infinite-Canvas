# -*- coding: utf-8 -*-
"""静态检查：函数**签名缺少参数**但函数体在用（→ 运行期 TypeError）。

⚠️ 这类 bug 最阴险：代码能编译、能导入，**只有真正走到那条分支**才炸。
   实例（用户 2026-10-21 报「视频节点生成不出来」）：
     `generate_video` 回退旧版协议时传 `on_conversation_id=...`，
     但 `_generate_v1` 的签名里没这个参数 → TypeError → 旧版协议任务全挂。
   而新版协议是**正常**的 → 只在「新版提交失败」时才炸 → 极难复现。

检查方式：AST 解析每个函数，比对「形参集合」与「函数体里用到的自由变量」。
只看**模块级/外层**定义的回调类参数（on_xxx / extra / model 等），
避免把局部变量误报。

运行：.venv/Scripts/python.exe tests/verify_func_signatures.py
"""
import ast
import glob
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend")

# 这些名字是「跨函数传递的回调/配置」→ 出现在函数体里但不在签名里 = 漏参数
# ⚠️ 只收 on_xxx 这类**回调**和少数明确跨层传递的配置。
#    绝不能收 prompt/model/client/ratio… —— 它们多半来自 Pydantic 模型体
#    （body.xxx）或闭包，不是函数参数，误报率极高。
WATCH = {
    "on_conversation_id", "on_confirmed", "on_confirm_request", "on_progress",
    "on_retry", "on_status",
}

problems = []
scanned = 0

for f in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True):
    rel = os.path.relpath(f, ROOT)
    try:
        src = open(f, encoding="utf-8").read()
        tree = ast.parse(src, filename=f)
    except SyntaxError as e:
        problems.append(f"{rel}: 语法错误 → {e}")
        continue

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        scanned += 1
        args = {a.arg for a in node.args.args}
        args |= {a.arg for a in node.args.kwonlyargs}
        if node.args.vararg:
            args.add(node.args.vararg.arg)
        if node.args.kwarg:
            args.add(node.args.kwarg.arg)

        # 函数体里引用的名字（排除嵌套函数的局部作用域，只取本函数直接用到的）
        body = node.body
        used = set()
        # ⚠️ 排除**函数内部自己定义**的局部名（如 qrlogin.start 里定义的
        #    `def on_status(...)` 局部回调）—— 那些不是漏参数。
        local_defs = set()
        for stmt in body:
            for n in ast.walk(stmt):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    local_defs.add(n.name)
        for stmt in body:
            for n in ast.walk(stmt):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                    used.add(n.id)
        used -= local_defs

        missing = sorted(used & WATCH - args)
        if missing:
            problems.append(
                f"{rel}:{node.lineno}  {node.name}()  签名缺参数 {missing}"
                f"  ← 运行到这条分支就 TypeError"
            )

print(f"扫描 {scanned} 个函数")
if problems:
    print("\n发现问题：")
    for p in problems:
        print("  ✗", p)
    sys.exit(1)
print("全部通过 ✓（没有「签名缺参数」的函数）")
