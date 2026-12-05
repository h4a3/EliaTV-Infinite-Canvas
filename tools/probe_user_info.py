"""探测豆包账号信息接口：找一个能直接拿到昵称（且不需要 a_bogus 签名）的。"""
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(r"E:\doudoudoubao")
acc_id = sys.argv[1] if len(sys.argv) > 1 else "acc01"
sess = ROOT / "accounts" / acc_id / ".doubao_session.json"
d = json.loads(sess.read_text(encoding="utf-8"))
cookies = d.get("cookies", {})
cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36")

CANDIDATES = [
    ("https://www.doubao.com/passport/account/info", {}),
    ("https://www.doubao.com/api/user/info", {}),
    ("https://www.doubao.com/samantha/user/info", {}),
    ("https://www.doubao.com/api/user/profile", {}),
    # 扫码登录用的 passport 域名
    ("https://sso.doubao.com/passport/account/info", {}),
    ("https://www.doubao.com/passport/web/account/info", {}),
]

for url, extra in CANDIDATES:
    headers = {
        "Cookie": cookie_str,
        "User-Agent": UA,
        "Referer": "https://www.doubao.com/chat/",
        "Accept": "application/json, text/plain, */*",
    }
    headers.update(extra)
    try:
        r = httpx.get(url, headers=headers, timeout=12, follow_redirects=True)
        txt = r.text[:220].replace("\n", " ")
        print(f"[{r.status_code}] {url}")
        if r.status_code == 200:
            try:
                j = r.json()
                keys = list(j.keys())
                body = j.get("data") if isinstance(j.get("data"), dict) else None
                print(f"     顶层键={keys}")
                if body:
                    print(f"     data 键={list(body.keys())[:14]}")
                    for k in ("nickname", "nick_name", "name", "user_name", "username",
                              "display_name", "unique_name", "screen_name", "uid", "user_id"):
                        if k in body:
                            print(f"     ★ {k} = {body[k]!r}")
            except Exception:
                print(f"     非 JSON: {txt}")
        else:
            print(f"     {txt[:120]}")
    except Exception as e:
        print(f"[ERR] {url}  {type(e).__name__}: {e}")
