# -*- coding: utf-8 -*-
"""对比 HEAD 与当前 index.css 的**顶层选择器**列表，找出所有被删掉的规则块。
按「块」为单位（选择器 + 它的 {...}），忽略纯注释差异。"""
import re, subprocess

HEAD = subprocess.run(["git", "show", "HEAD:frontend/src/index.css"],
                      cwd="E:/EliaTV-Infinite-Canvas", capture_output=True, text=True,
                      encoding="utf-8").stdout
CUR = open("E:/EliaTV-Infinite-Canvas/frontend/src/index.css", encoding="utf-8").read()


def blocks(css):
    """切出顶层「选择器 { ... }」块，返回 {选择器: 块文本}。"""
    out = {}
    i = 0
    n = len(css)
    while i < n:
        # 跳过注释
        if css.startswith("/*", i):
            j = css.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if css[i] in " \t\r\n":
            i += 1
            continue
        # 读选择器直到 '{'
        j = css.find("{", i)
        if j < 0:
            break
        sel = " ".join(css[i:j].split())
        # 跳到配对 '}'（支持一层 @media 嵌套）
        k = j + 1
        depth = 1
        while k < n and depth:
            if css.startswith("/*", k):
                e = css.find("*/", k + 2)
                k = n if e < 0 else e + 2
                continue
            if css[k] == "{":
                depth += 1
            elif css[k] == "}":
                depth -= 1
            k += 1
        body = css[j:k]
        if sel and not sel.startswith("@"):
            out.setdefault(sel, body)
        elif sel.startswith("@"):
            # @media / @supports：递归里面的规则
            out.setdefault(sel, body)
        i = k
    return out


h = blocks(HEAD)
c = blocks(CUR)
hkeys, ckeys = set(h), set(c)

missing = sorted(hkeys - ckeys)
print(f"HEAD 规则数 {len(hkeys)}  当前 {len(ckeys)}")
print(f"\n=== 当前缺失的规则（{len(missing)} 条）===")
for k in missing:
    first = " ".join(h[k].split())[:110]
    print(f"  {k}\n      {first}")
