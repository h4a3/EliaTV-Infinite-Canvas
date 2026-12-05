# -*- coding: utf-8 -*-
"""深挖 LibTV 的粒子实现。
上次只扫了首页 HTML 里引用的 chunk —— 画布的实际代码很可能在
**运行时动态加载**的 chunk 里（Next.js 的 chunk manifest / 预加载清单）。
"""
import re, json
import httpx
from concurrent.futures import ThreadPoolExecutor

BASE = "https://liblibai-web-static.liblib.cloud/liblibtv_online/static/_next/static/chunks/"
c = httpx.Client(trust_env=True, timeout=30, follow_redirects=True)

html = c.get("https://www.liblib.tv/canvas?spaceId=11862380").text

# 1) 页面里直接引用的
urls = set(re.findall(r'src="([^"]+\.js[^"]*)"', html))
urls |= set(re.findall(r'href="([^"]+\.css[^"]*)"', html))
print(f"页面直接引用: {len(urls)}")

# 2) 从 JS 里挖出**所有** chunk 路径（Next 会把文件名列表写进 build manifest）
extra = set()
for u in list(urls)[:40]:
    try:
        t = c.get(u, timeout=15).text
        # 形如 "static/chunks/xxxx.js" 或 123:"abc" 的 chunk map
        for m in re.finditer(r'["\'](?:static/chunks/)?([0-9a-z_\-]{6,})\.js["\']', t):
            extra.add(BASE + m.group(1) + ".js")
    except Exception:
        pass
urls |= extra
print(f"加上挖到的: {len(urls)}")

PAT = re.compile(
    r'(getTotalLength|strokeDashoffset|dashoffset|getPointAtLength|createElementNS)', re.I)


def scan(u):
    try:
        t = c.get(u, timeout=20).text
        if len(t) < 2500:
            return []
        out = []
        for m in PAT.finditer(t):
            seg = t[max(0, m.start() - 420):m.start() + 300]
            if re.search(r'edge|Edge|flow|Flow|connect|Connect|line|Link', seg):
                out.append((u.split("/")[-1][:30], m.group(1),
                            seg.replace("\n", " ")))
        return out
    except Exception:
        return []


res = []
with ThreadPoolExecutor(12) as ex:
    for r in ex.map(scan, list(urls)):
        res.extend(r)

print(f"命中片段: {len(res)}  文件: {len({x[0] for x in res})}")
for f, key, seg in res[:8]:
    print(f"\n===== {f}  [{key}] =====")
    print(seg[:520])
