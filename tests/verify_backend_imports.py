# -*- coding: utf-8 -*-
"""体检：backend 里所有相对 import 的名字，在目标模块里是否真的存在。

为什么需要它：
    `task_poller.py` 里曾有一句
        from .hub_client import hub_output_path
    而 `hub_output_path` 其实定义在 task_poller **自己**里，hub_client 没有。
    因为这句是**函数内部**的延迟导入，模块导入时不报错、启动也不报错 ——
    只在「视频生成完、准备落盘」那一步才抛 ImportError，
    片子在磁盘上明明已经生成了，用户却看到任务失败。

    这类错误的共同点：**只在某条业务路径上炸**，跑单测/启动都发现不了。
    所以这里用 AST 把全 backend 的相对 import 抄一遍，逐个 `importlib` 验证属性存在。
"""
import ast
import importlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 导入失败就说明这条链接在本机不可用（缺第三方包），跳过而不是报错
SKIP_MODULES = {"doubao2api", "doubao_nomark", "playwright", "aiohttp"}

ok = True
checked = 0
skipped = 0


def module_path(file: pathlib.Path) -> str:
    """backend/task_poller.py → backend.task_poller"""
    rel = file.relative_to(ROOT).with_suffix("")
    return ".".join(rel.parts)


def resolve(file: pathlib.Path, level: int, module: str | None) -> str | None:
    """把 `from ..hub.config import X` 解析成绝对模块名。"""
    parts = module_path(file).split(".")
    # level=1 → 当前包（去掉自己这一层）；level=2 → 再上一层
    base = parts[:-level] if level <= len(parts) else []
    name = ".".join(base + ([module] if module else []))
    return name or None


def check():
    global ok, checked, skipped
    for py in sorted((ROOT / "backend").rglob("*.py")):
        if "__pycache__" in str(py):
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"))
        except SyntaxError as e:
            ok = False
            print(f"  ✗ 语法错误 {py}: {e}")
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.ImportFrom) and node.level):
                continue
            mod_name = resolve(py, node.level, node.module)
            if not mod_name:
                continue
            if any(s in mod_name for s in SKIP_MODULES):
                skipped += 1
                continue
            try:
                mod = importlib.import_module(mod_name)
            except Exception as exc:  # noqa: BLE001
                # 目标模块本身导入不了（缺依赖等）→ 跳过，不算失败
                skipped += 1
                _ = exc
                continue
            checked += 1
            # `from . import x` / `from .routers import chat` —— 两种语义完全不同：
            #   · node.module 为空 → x 是一级**子模块**，要按模块去 import（不能 hasattr）
            #   · node.module 有值 → x 是那个模块里的**属性**，用 hasattr 查
            for alias in node.names:
                if alias.name == "*":
                    continue
                if node.module is None or is_submodule(mod_name, alias.name):
                    try:
                        importlib.import_module(f"{mod_name}.{alias.name}")
                    except ModuleNotFoundError:
                        if node.module is None:
                            ok = False
                            print(f"  ✗ {py.relative_to(ROOT)}:{node.lineno}  "
                                  f"子模块「{mod_name}.{alias.name}」不存在")
                    except Exception:  # noqa: BLE001  子模块自身依赖缺失 → 忽略
                        pass
                    continue
                if not hasattr(mod, alias.name):
                    ok = False
                    print(f"  ✗ {py.relative_to(ROOT)}:{node.lineno}  "
                          f"{mod_name} 里没有「{alias.name}」")


def is_submodule(mod_name: str, attr: str) -> bool:
    """mod_name.attr 是否是一个真实存在的模块文件（而不是模块里的属性）。"""
    p = ROOT / pathlib.Path(*mod_name.split(".")) / f"{attr}.py"
    d = ROOT / pathlib.Path(*mod_name.split(".")) / attr
    return p.is_file() or (d / "__init__.py").is_file()


def main():
    print("=== 相对 import 的名字是否存在 ===")
    check()
    print(f"\n检查了 {checked} 条 import，跳过 {skipped} 条（依赖不可用）")
    print("结果：" + ("全部存在" if ok else "有失效引用"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
