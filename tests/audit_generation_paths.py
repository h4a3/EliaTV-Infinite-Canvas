# -*- coding: utf-8 -*-
"""生成链路静态审计（**只读**，不改任何代码/数据）。

抓的是「能 import、能启动，只有跑到那条分支才炸」的 bug —— 这类最难发现：

  ① **路由装饰器错位**：`@router.post(...)` 下面紧跟的第一个函数不是路由处理函数
     （实例：装饰到了返回 bool 的辅助函数上 → POST /api/generate/video 返回 `false`，
      真正的 generate_video 从未注册）。

  ② **调用方传了函数签名里没有的关键字参数**：运行到那次调用就 TypeError
     （实例：`_generate_v1(on_conversation_id=...)` 但 `_generate_v1` 签名没有它
      → 旧版协议所有任务必失败）。

  ③ **生成接口没有幂等键 / 幂等键每次点击都变**（连点 = 重复调上游计费）。

  ④ **提交阶段的重试/回退**：可能把同一条提示词发给上游两次
     （实例：v2 失败 → 回退 v1 → 豆包出现两个会话）。

用法：`.venv/Scripts/python.exe tests/audit_generation_paths.py`
"""
from __future__ import annotations

import ast
import glob
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
BACKEND = os.path.join(ROOT, "backend")
FRONTEND = os.path.join(ROOT, "frontend", "src")

findings: list[tuple[str, str, str]] = []   # (severity, where, detail)


def add(sev: str, where: str, detail: str) -> None:
    findings.append((sev, where, detail))


# ── 收集后端所有函数定义（name → 形参集合 / 是否有 **kwargs）────────────────
funcs: dict[str, tuple[set[str], bool, str]] = {}
trees: dict[str, ast.Module] = {}

for f in glob.glob(os.path.join(BACKEND, "**", "*.py"), recursive=True):
    rel = os.path.relpath(f, ROOT)
    try:
        src = open(f, encoding="utf-8").read()
        tree = ast.parse(src, filename=f)
    except SyntaxError as e:
        add("P0", rel, f"语法错误：{e}")
        continue
    trees[rel] = tree
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            params = {a.arg for a in node.args.args} | {a.arg for a in node.args.kwonlyargs}
            if node.args.vararg:
                params.add(node.args.vararg.arg)
            has_kwargs = node.args.kwarg is not None
            # 同名函数可能有多处定义（不同文件）→ 取「参数最宽」的那个，减少误报
            prev = funcs.get(node.name)
            if prev is None or len(params) >= len(prev[0]):
                funcs[node.name] = (params, has_kwargs, rel)


# ── ① 路由装饰器错位 ─────────────────────────────────────────────────────
print("① 路由装饰器完整性")
route_count = 0
for rel, tree in trees.items():
    if "routers" not in rel and not rel.endswith("app.py"):
        continue
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            src_seg = ast.unparse(dec)
            if not re.match(r"^router\.(get|post|put|patch|delete)\(", src_seg):
                continue
            route_count += 1
            if node.name.startswith("_") and not node.name.startswith("__"):
                add("P0", f"{rel}:{node.lineno}",
                    f"{src_seg} 装饰的是辅助函数 `{node.name}`（下划线开头）→ "
                    f"真正的路由处理函数没注册")
print(f"   扫描 {route_count} 个路由装饰器")


# ── ② 关键字参数与签名不匹配 ─────────────────────────────────────────────
print("\n② 调用方关键字参数 vs 被调函数签名")
kw_checked = 0
for rel, tree in trees.items():
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Name):
            continue  # 只查本地函数名，不查 obj.method()
        name = node.func.id
        info = funcs.get(name)
        if not info:
            continue
        params, has_kwargs, def_file = info
        if has_kwargs:
            continue
        for kw in node.keywords:
            if kw.arg is None:
                continue
            kw_checked += 1
            if kw.arg not in params:
                add("P0", f"{rel}:{node.lineno}",
                    f"调用 `{name}(..., {kw.arg}=...)` 但 `{name}` 定义在 {def_file} "
                    f"且没有该参数 → 运行到这儿就 TypeError")
print(f"   检查 {kw_checked} 个关键字实参")


# ── ③ 生成接口的幂等键 ───────────────────────────────────────────────────
print("\n③ 生成接口幂等键")
gen_routes: dict[str, str] = {}
for rel, tree in trees.items():
    if "routers" not in rel:
        continue
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            seg = ast.unparse(dec)
            m = re.match(r'^router\.post\(["\']([^"\']+)["\']', seg)
            if m and "generate" in m.group(1):
                gen_routes[m.group(1)] = f"{rel}:{node.lineno}"
has_idem = {}
for rel, tree in trees.items():
    if "routers" not in rel:
        continue
    src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
    for route in gen_routes:
        # 同一个文件里，_find_by_client_op 出现在 generate 相关函数中即视为有幂等
        pass
for route, where in sorted(gen_routes.items()):
    src = open(os.path.join(ROOT, where.split(":")[0]), encoding="utf-8").read()
    # ⚠️ 幂等有两种实现，都算合格：
    #    · 复用 `_find_by_client_op`  → tasks 表按 client_op_id 查
    #    · 自己内联查/写 `client_op_id`（语音接口就是这种）
    ok = ("_find_by_client_op" in src) or ("client_op_id" in src)
    if ok and "_find_by_client_op" not in src:
        # 内联实现必须**先占位再 await**，否则并发会双扣费
        ok = "running" in src
    has_idem[route] = ok
    print(f"   {route:<28} {'✓ 有幂等去重' if ok else '✗ 无幂等去重'}")
    if not ok:
        add("P1", where, f"{route} 没有 client_op_id 去重 → 连点会重复调上游计费")

# 前端幂等键是否每次点击都变
fe_files = glob.glob(os.path.join(FRONTEND, "**", "*.tsx"), recursive=True)
volatile = []
for f in fe_files:
    src = open(f, encoding="utf-8").read()
    for m in re.finditer(r"client_op_id:\s*([^,\n]+)", src):
        expr = m.group(1)
        # ⚠️ `xxxRef.current || (xxxRef.current = ...)` 这种是**已做稳定化**的写法：
        #   一次点击周期内 key 不变、成功后清空 → 不算问题。
        if "Ref.current" in expr:
            continue
        if "Date.now()" in expr:
            line = src[: m.start()].count("\n") + 1
            volatile.append((os.path.relpath(f, ROOT), line, expr.strip()))
print(f"\n   前端 client_op_id 里含 Date.now() 的：{len(volatile)} 处")
for rel, line, expr in volatile:
    print(f"     {rel}:{line}  {expr}")
    add("P2", f"{rel}:{line}",
        f"幂等键 `{expr}` 每次点击都变 → 只能防「同一次提交的重发」，"
        f"防不住连点/重复点击")


# ── ④ 提交阶段的重试/回退（可能重复发给上游）─────────────────────────────
print("\n④ 提交阶段的重试 / 回退")
v2 = os.path.join(BACKEND, "hub", "video_v2.py")
rn = os.path.join(BACKEND, "hub", "runner.py")
if os.path.exists(v2) and os.path.exists(rn):
    vsrc = open(v2, encoding="utf-8").read()
    rsrc = open(rn, encoding="utf-8").read()
    # 回退旧版是否受 delivered 保护
    guarded = "getattr(exc, \"delivered\", False)" in rsrc
    print(f"   v2→v1 回退受 delivered 保护：{'✓' if guarded else '✗'}")
    if not guarded:
        add("P0", "backend/hub/runner.py",
            "回退旧版协议没有 delivered 保护 → 提示词可能被发两次")

    # 提交函数的重试是否**只覆盖连接阶段**（关键判据）
    submit_retry = re.search(r"run_with_retry\(\s*_do_submit", vsrc)
    strict = "retry_if=is_connect_stage_error" in vsrc
    print(f"   提交重试限定连接阶段：{'✓' if strict else '✗'}")
    if submit_retry and not strict:
        add("P0", "backend/hub/video_v2.py",
            "提交请求的自动重试没有限定「连接阶段」→ 请求已发出后断开时会重发提示词")

    # 人机验证后重新提交：必要流程，仅提示（豆包要求验证时消息不会被受理）
    if "人机验证后重新提交" in vsrc and strict:
        print("   人机验证后重新提交：保留（验证期间消息不会被受理，重提是必要的）")


# ── ⑥ 前端生成请求必须带 force（否则「重新生成同一提示词」被静默吞掉）──────
print("\n⑥ 前端生成请求带 force")
for f in fe_files:
    src = open(f, encoding="utf-8").read()
    for m in re.finditer(r"api\.post\(['\"](/api/generate/(?:video|image))['\"]", src):
        # 往后的 1200 字符里找 force
        seg = src[m.start(): m.start() + 1200]
        has_force = re.search(r"force\s*:", seg) is not None
        rel2 = os.path.relpath(f, ROOT)
        if has_force:
            print(f"   {rel2} → {m.group(1)} 带 force ✓")
        else:
            add("P1", rel2,
                f"{m.group(1)} 的请求没带 force=true → 用户「重新生成同一提示词」"
                f"会被后端 10 分钟内容级去重静默吞掉（拿到旧任务）")

# ── ⑤ 幂等键是否**持久化**（不只是组件内存）─────────────────────────────
print("\n⑤ 幂等键持久化")
nodes_src_path = os.path.join(FRONTEND, "components", "nodes.tsx")
if os.path.exists(nodes_src_path):
    nodes_src = open(nodes_src_path, encoding="utf-8").read()
    uses_guard = "from '../submitGuard'" in nodes_src
    print(f"   前端使用 submitGuard（op id 写进节点 meta）：{'✓' if uses_guard else '✗'}")
    if not uses_guard:
        add("P1", "frontend/src/components/nodes.tsx",
            "生成提交的幂等键没有走 submitGuard（节点 meta 持久化）→ 刷新即丢，"
            "重试会变成第二个任务/重复扣费")
    # op id 不能只存在 ref 里
    bare_ref = re.findall(r"client_op_id://s*//w*[Oo]pIdRef", nodes_src)
    if bare_ref:
        add("P1", "frontend/src/components/nodes.tsx",
            f"仍有 {len(bare_ref)} 处把 client_op_id 取自 ref（刷新丢失）")

print(f"\n{'=' * 62}")
if not findings:
    print("未发现问题 ✓")
    sys.exit(0)

order = {"P0": 0, "P1": 1, "P2": 2}
findings.sort(key=lambda x: (order.get(x[0], 9), x[1]))
print(f"共 {len(findings)} 条：")
for sev, where, detail in findings:
    print(f"\n[{sev}] {where}")
    print(f"      {detail}")

p0 = sum(1 for s, _, _ in findings if s == "P0")
sys.exit(1 if p0 else 0)
