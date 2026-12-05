# -*- coding: utf-8 -*-
"""实测生图：直接打 hub 的 /api/image，验证额度修复后能否出图。
⚠️ 必须绕过本机 http_proxy（它会劫持 127.0.0.1 → 502 / upstream connect failed）。
"""
import json, time, urllib.request

BASE = "http://127.0.0.1:8100"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path, timeout=30):
    with OPENER.open(BASE + path, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


print("=== 调用前账号状态 ===")
for a in get("/api/hub/state")["accounts"]:
    print(f"  {a['id']} logged_in={a['logged_in']} "
          f"image_available={a.get('img_available')} "
          f"img_remaining={a.get('img_quota_remaining')}")

print("\n=== 发起生图 ===")
# ⚠️ `/api/hub/image` 是 backend/routers/hub.py 的路由，收 **JSON**（DoubaoImageIn），
#    不是 multipart —— hub 内部的 /api/image 才是 Form。别搞混。
body = json.dumps({
    "prompt": "一只橘猫趴在窗台上晒太阳，暖色调，写实风格",
    "ratio": "16:9",
    "model": "doubao-seedream-5-0-lite",
}).encode()

req = urllib.request.Request(
    BASE + "/api/hub/image", data=body, method="POST",
    headers={"Content-Type": "application/json"})
t0 = time.time()
try:
    with OPENER.open(req, timeout=180) as r:
        res = json.loads(r.read() or b"{}")
    print(f"✓ HTTP {r.status}  {time.time()-t0:.1f}s")
    print(json.dumps(res, ensure_ascii=False)[:400])
except urllib.error.HTTPError as e:
    print(f"✗ HTTP {e.code}")
    print(e.read().decode("utf-8", "replace")[:500])
except Exception as e:
    print("✗", type(e).__name__, e)

print("\n=== 调用后账号状态 ===")
for a in get("/api/hub/state")["accounts"]:
    print(f"  {a['id']} img_used={a.get('img_quota_used')} "
          f"video_used={a.get('quota_used')} "
          f"image_available={a.get('img_available')} "
          f"video_available={a.get('available')}")
