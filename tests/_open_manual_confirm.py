# -*- coding: utf-8 -*-
"""Open Doubao conversation in a visible browser for human confirmation."""
import json
import sys
from pathlib import Path

HUB_ROOT = Path(r"E:\doudoudoubao")
sys.path.insert(0, str(HUB_ROOT))
from hub.browser_confirm import open_manual_confirm_in_browser

account = sys.argv[1]
conv = sys.argv[2]
timeout = int(sys.argv[3]) if len(sys.argv) > 3 else 240
session = json.load(open(HUB_ROOT / "accounts" / account / ".doubao_session.json", encoding="utf-8"))
cookies = session.get("cookies") or {}
print(f"opening {account} {conv}", flush=True)
open_manual_confirm_in_browser(cookies, conv, None, timeout)
print("closed", flush=True)
