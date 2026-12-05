# -*- coding: utf-8 -*-
"""扫描「还在用旧代码 / 前后端对不上」的地方。

思路：把三份事实交叉比对
  A. 前端实际调用的接口路径（`api.xxx('...')` / `fetch('...')`）
  B. 后端注册的路由（OpenAPI + `/hub` 子应用）
  C. 前端 UI 上的按钮/入口（title 有、但点了没东西）

输出四张表：
  ① 前端调用但**后端没有**的路由   ← 最危险（点了 404/405）
  ② 后端有但**前端从不调用**的接口 ← 旧代码残留
  ③ 代码里引用了**已不存在的类名/标记**（CSS class、事件名）
  ④ 组件定义了但**没有任何渲染引用**
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FE = os.path.join(ROOT, "frontend", "src")
print(f"扫描 {FE}\n")

# ── A. 前端调用的路径 ────────────────────────────────────────────────
CALL_RE = re.compile(
    r"""(?:api\.(?:get|post|put|patch|del|raw)|\bfetch)\(\s*[`'"]([^`'"]+)[`'"]""")
fe_paths = {}
for dirpath, _, names in os.walk(FE):
    for n in names:
        if not n.endswith((".ts", ".tsx")):
            continue
        p = os.path.join(dirpath, n)
        try:
            txt = open(p, encoding="utf-8").read()
        except Exception:  # noqa: BLE001
            continue
        for m in CALL_RE.finditer(txt):
            raw = m.group(1)
            if not raw.startswith("/"):
                continue
            # 模板变量归一：`/api/tasks/${id}/cancel` → /api/tasks/{}/cancel
            norm = re.sub(r"\$\{[^}]*\}", "{}", raw)
            norm = norm.split("?")[0]
            fe_paths.setdefault(norm, set()).add(os.path.relpath(p, ROOT))

# ── B. 后端路由 ──────────────────────────────────────────────────────
sys.path.insert(0, ROOT)
try:
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        os.environ.pop(k, None)
    import backend.app as A  # noqa: E402
    spec = A.app.openapi()
    be_routes = []   # (method, path)
    for path, methods in spec.get("paths", {}).items():
        for m in methods:
            be_routes.append((m.upper(), path))
except Exception as e:  # noqa: BLE001
    print(f"读 OpenAPI 失败：{e}")
    be_routes = []

# hub 子应用（不进 OpenAPI）
hub_routes = []
try:
    txt = open(os.path.join(ROOT, "backend", "hub", "server.py"), encoding="utf-8").read()
    for m in re.finditer(r'@app\.(get|post|put|delete|patch)\("([^"]+)"', txt):
        hub_routes.append((m.group(1).upper(), "/hub" + m.group(2)))
except Exception:  # noqa: BLE001
    pass

all_routes = be_routes + hub_routes


def route_matches(fe_path):
    """前端路径能否匹配某条后端路由（{}/{} 与 {param} 都算通配）。"""
    cand = fe_path
    for method, rp in all_routes:
        rnorm = re.sub(r"\{[^}]*\}", "{}", rp)
        if rnorm == cand:
            return True, f"{method} {rp}"
    # 前端路径里有 `{}` 通配，后端是具体名；也可能反过来
    return False, ""


print("① 前端调用但后端没有的路由")
missing = []
for fp in sorted(fe_paths):
    ok, _ = route_matches(fp)
    if not ok:
        missing.append(fp)
        users = sorted(fe_paths[fp])
        print(f"   ✗ {fp}")
        for u in users[:3]:
            print(f"        ← {u}")
if not missing:
    print("   （无）")

print("\n② 后端有但前端从不调用的接口（疑似旧代码残留）")
called_norms = set(fe_paths)
dead = []
for method, rp in sorted(all_routes):
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        continue
    rnorm = re.sub(r"\{[^}]*\}", "{}", rp).split("?")[0]
    hit = any(c == rnorm or (c.endswith("{}") and rnorm.startswith(c[:-2])) for c in called_norms)
    if not hit:
        dead.append((method, rp))
# 只打印非静态、非框架内置的
for method, rp in dead:
    if rp in ("/", "/app/", "/api/version", "/api/health"):
        continue
    print(f"   · {method:<6} {rp}")
print(f"   共 {len(dead)} 条（含少量框架/静态路由）")

print("\n③ 代码里引用了已不存在的 CSS 类 / 事件名")
# 前端源码里出现的 className 片段，检查对应 CSS 是否存在定义（只抽查 cv-*/dock-*/composer-* 这类自定义前缀）
css = ""
for n in ("index.css",):
    p = os.path.join(FE, n)
    if os.path.exists(p):
        css += open(p, encoding="utf-8").read()
# 也扫组件内联 <style>
used = set()
for dirpath, _, names in os.walk(FE):
    for n in names:
        if n.endswith((".tsx", ".ts")):
            try:
                t = open(os.path.join(dirpath, n), encoding="utf-8").read()
            except Exception:  # noqa: BLE001
                continue
            for m in re.finditer(r"className=\"([^\"]*(?:cv-|dock-|composer-|node-|vid-)[^\"]*)\"", t):
                for cls in m.group(1).split():
                    if cls.startswith(("cv-", "dock-", "composer-", "node-", "vid-")):
                        used.add(cls)
orphan = sorted(c for c in used if c not in css)
if orphan:
    for c in orphan[:15]:
        print(f"   · .{c} （CSS 里没有定义）")
    print(f"   共 {len(orphan)} 个（可能由 Tailwind 任意值或别的 css 定义，仅作参考）")
else:
    print("   （无）")

print("\n④ 组件定义了但没有任何渲染引用")
comp_dir = os.path.join(FE, "components")
for n in sorted(os.listdir(comp_dir)):
    if not n.endswith(".tsx"):
        continue
    base = n[:-4]
    if base[0].islower():
        continue
    used_anywhere = False
    for dirpath, _, names in os.walk(FE):
        for m in names:
            if m == n or not m.endswith((".ts", ".tsx")):
                continue
            try:
                t = open(os.path.join(dirpath, m), encoding="utf-8").read()
            except Exception:  # noqa: BLE001
                continue
            if re.search(rf"\b{re.escape(base)}\b", t):
                used_anywhere = True
                break
        if used_anywhere:
            break
    if not used_anywhere:
        print(f"   · {n} 从未被 import/使用")

print("\n= 完成 =")
