"""从本机已登录的豆包客户端 / 浏览器里，直接导入账号（免扫码）。

用户 2026-11-17：
  「添加多同步桌面端的豆包账号，和工作版豆包的账号，自动识别路径」
  「先测试网页端的能不能添加」
  「这个项目是开源的，要符合所有电脑，不要只针对我这台设备」

设计原则（开源优先，必须遵守）：
  1. **零硬编码**：路径全部从环境变量推导（LOCALAPPDATA / APPDATA / HOME），
     目录名用**通配匹配**（`*oubao*`），不写死用户名、盘符、客户端名。
  2. **多源**：豆包普通版 / 工作版 / 未来新增的客户端（名字带 doubao 即可）、
     Chrome / Edge / Brave 等 Chromium 系浏览器，全部自动发现。
  3. **失败可控**：任何一步失败都返回结构化结果（成功/跳过/原因），不抛异常打断整批导入。
  4. **依赖可声明**：只依赖 `pywin32`（DPAPI）+ `pycryptodome`（AES-GCM），
     已写进 requirements.txt；缺依赖时给明确提示而不是崩溃。
  5. **非 Windows 优雅降级**：只在 Windows 上工作（DPAPI 是 Windows 专有），
     其它平台返回「不支持」。

技术要点：
  · Chromium 系把 cookie 存在 SQLite 的 `Cookies` 表，值用 DPAPI 主密钥 + AES-256-GCM 加密；
  · Windows 上 `Local State` → `os_crypt.encrypted_key`（Base64，前缀 DPAPI）→
    `CryptUnprotectData` 得到 AES 主密钥；
  · **Chrome 130+ 会在明文前追加 32 字节 SHA256(host_key)**（domain binding），
    必须去掉，否则 sessionid 前面带乱码，请求必失败（这是实测踩到的）。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

# ── 可选依赖：缺了要能给出人话提示，不能 import 就炸 ──────────────────
try:
    import win32crypt  # type: ignore
    _HAS_DPAPI = True
except Exception:  # noqa: BLE001
    _HAS_DPAPI = False

try:
    from Crypto.Cipher import AES  # type: ignore
    _HAS_AES = True
except Exception:  # noqa: BLE001
    _HAS_AES = False


# 豆包登录必需的 cookie 名（有 sessionid 才算登录态）
_REQUIRED = ("sessionid",)
# 想额外带上的（有就带，没有不影响登录）
_WANTED = (
    "sessionid_ss", "sid_tt", "sid_guard", "multi_sids", "d_ticket",
    "passport_auth_status", "passport_auth_status_ss", "passport_csrf_token",
    "passport_csrf_token_default", "msToken", "ttwid", "s_v_web_id",
    "n_mh", "has_biz_token", "passport_mfa_token", "uid_tt", "uid_tt_ss",
)


def supported() -> tuple[bool, str]:
    """当前平台/依赖是否支持导入。"""
    if os.name != "nt":
        return False, "仅支持 Windows（cookie 解密依赖 Windows 的 DPAPI）"
    if not _HAS_DPAPI:
        return False, "缺少 pywin32，请先 pip install pywin32"
    if not _HAS_AES:
        return False, "缺少 pycryptodome，请先 pip install pycryptodome"
    return True, ""


# ══ ① 自动发现可导入的源 ══════════════════════════════════════════

def _user_data_roots() -> List[Path]:
    """所有可能的「应用数据根目录」（不写死用户名）。"""
    roots: List[Path] = []
    for env in ("LOCALAPPDATA", "APPDATA", "PROGRAMDATA"):
        v = os.environ.get(env)
        if v:
            roots.append(Path(v))
    # 多用户机器：C:\Users\* 下每个用户的 AppData\Local
    users = Path(os.environ.get("SystemDrive", "C:") + os.sep) / "Users"
    if users.is_dir():
        try:
            for u in users.iterdir():
                cand = u / "AppData" / "Local"
                if cand.is_dir():
                    roots.append(cand)
        except Exception:  # noqa: BLE001
            pass
    # 去重 + 只留存在的
    seen = set()
    out = []
    for r in roots:
        key = str(r).lower()
        if key in seen or not r.is_dir():
            continue
        seen.add(key)
        out.append(r)
    return out


def discover_sources() -> List[Dict[str, Any]]:
    """扫描本机所有「已登录豆包的」客户端与浏览器。

    返回 [{kind, name, path, cookies_db, local_state}]，`kind` 是 `client` / `browser`。
    """
    found: List[Dict[str, Any]] = []
    for root in _user_data_roots():
        try:
            entries = list(root.iterdir())
        except Exception:  # noqa: BLE001
            continue
        for d in entries:
            if not d.is_dir():
                continue
            low = d.name.lower()
            # ── 豆包客户端：目录名带 doubao（Doubao / DoubaoWork / 以后的新版都能命中）
            if "doubao" in low or "豆包" in d.name:
                ud = d / "User Data"
                if not (ud / "Local State").exists():
                    continue
                # ⚠️ 客户端和浏览器是**同一套 Chromium 目录结构**：
                #   Cookies 在 `User Data\Default\Network\Cookies`，
                #   不是 `User Data\Network\Cookies`。
                #   （第一版把 base 传成 User Data，导致客户端一个都发现不了——实测踩到。）
                #   客户端也可能有多个 profile（登录了不同账号），一并遍历。
                for prof in _chromium_profiles(ud):
                    ck = _pick_cookies_db(prof)
                    if not ck:
                        continue
                    suffix = "" if prof.name == "Default" else f" {prof.name}"
                    found.append({
                        "kind": "client",
                        "name": f"{d.name}{suffix}",
                        "path": str(prof),
                        "cookies_db": str(ck),
                        "local_state": str(ud / "Local State"),
                    })
                continue
            # ── Chromium 系浏览器：Google\Chrome、Microsoft\Edge、BraveSoftware\Brave-Browser…
            if low in ("google", "microsoft", "bravesoftware", "chromium", "vivaldi"):
                for prod in d.iterdir() if d.is_dir() else []:
                    ud = prod / "User Data"
                    if not (ud / "Local State").exists():
                        continue
                    for prof in _chromium_profiles(ud):
                        ck = _pick_cookies_db(prof)
                        if ck:
                            found.append({
                                "kind": "browser",
                                "name": f"{prod.name} {prof.name}",
                                "path": str(prof),
                                "cookies_db": str(ck),
                                "local_state": str(ud / "Local State"),
                            })
    return found


def _chromium_profiles(user_data: Path) -> List[Path]:
    """浏览器可能有 Default / Profile 1 / Profile 2…"""
    out = []
    try:
        for p in user_data.iterdir():
            if p.is_dir() and (p.name == "Default" or p.name.startswith("Profile")):
                out.append(p)
    except Exception:  # noqa: BLE001
        pass
    if not out:
        out.append(user_data / "Default")
    return [p for p in out if p.is_dir()]


def _pick_cookies_db(base: Path) -> Optional[Path]:
    """Cookie 文件在新版在 Network/ 下，老版在根目录。"""
    for rel in ("Network/Cookies", "Cookies"):
        p = base / rel
        if p.exists():
            return p
    return None


# ══ ② 解密 ════════════════════════════════════════════════════════

def _master_key(user_data: Path) -> Optional[bytes]:
    """从 Local State 取 AES 主密钥（DPAPI 解一次）。"""
    try:
        ls = json.loads((user_data / "Local State").read_text(encoding="utf-8"))
        enc = base64.b64decode(ls["os_crypt"]["encrypted_key"])
    except Exception:  # noqa: BLE001
        return None
    if enc[:5] != b"DPAPI":
        return None
    try:
        return win32crypt.CryptUnprotectData(enc[5:], None, None, None, 0)[1]
    except Exception:  # noqa: BLE001
        return None


def _decrypt(key: bytes, enc: bytes, host: str) -> str:
    """解密一条 cookie（兼容 v10/v11 AES-GCM 与老式直接 DPAPI）。"""
    if not enc:
        return ""
    if enc[:3] in (b"v10", b"v11"):
        nonce, payload = enc[3:15], enc[15:]
        try:
            raw = AES.new(key, AES.MODE_GCM, nonce=nonce).decrypt_and_verify(
                payload[:-16], payload[-16:])
        except Exception:  # noqa: BLE001
            return ""
        # ⚠️ Chrome 130+：明文前 32 字节是 SHA256(host_key)，不去掉登录值就是乱码。
        if len(raw) > 32 and host:
            for cand in (host, host.lstrip(".")):
                if raw[:32] == hashlib.sha256(cand.encode()).digest():
                    raw = raw[32:]
                    break
        return raw.decode("utf-8", "ignore")
    try:  # 老格式
        return win32crypt.CryptUnprotectData(enc, None, None, None, 0)[1].decode("utf-8", "ignore")
    except Exception:  # noqa: BLE001
        return ""


def _read_cookies(src: Dict[str, Any]) -> tuple[Dict[str, str], str]:
    """读一个源的全部豆包 cookie。返回 (cookies, 错误说明)。

    ⚠️ 失败原因要**带出去**（不能只 return {}）：
       客户端**正在运行时会把 Cookies 文件独占锁死**，连只读都打不开
       （实测 `unable to open database file` / `PermissionError WinError 32`）。
       用户看到「未登录」会一头雾水，实际只需要**把那个客户端关掉**。
    """
    db = Path(src["cookies_db"])
    if not db.exists():
        return {}, "找不到 Cookies 文件"
    key = _master_key(Path(src["local_state"]).parent)
    if not key:
        return {}, "取不到解密主密钥（Local State 不可读）"
    tmpdir = None
    target = db
    try:
        # ⚠️ **客户端正在运行时会独占 Cookies 文件**（WinError 32 另一个程序正在使用），
        #   直接 copy 必失败。两条退路都要留：
        #     ① 能复制就复制一份读副本（最安全）；
        #     ② 复制不了 → 用 `immutable=1` 打开**原件**（让 SQLite 忽略锁，
        #        只读不写；cookie 文件是追加写，读到的是某一时刻的快照，够用）。
        tmpdir = Path(tempfile.mkdtemp(prefix="dbck_"))
        tmp = tmpdir / "Cookies"
        try:
            shutil.copy2(db, tmp)
            target = tmp
        except Exception:  # noqa: BLE001
            target = db        # 原件读（下面用 immutable=1）
            shutil.rmtree(tmpdir, ignore_errors=True)
            tmpdir = None
        uri = f"file:{target}?mode=ro" + ("" if tmpdir else "&immutable=1")
        con = sqlite3.connect(uri, uri=True)
        try:
            rows = con.execute(
                "SELECT name, host_key, encrypted_value, value FROM cookies "
                "WHERE host_key LIKE '%doubao%'"
            ).fetchall()
        finally:
            con.close()
    except PermissionError:
        return {}, f"{src['name']} 正在运行并独占了 Cookies 文件，请先退出该客户端再导入"
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        if "unable to open database file" in msg or "Permission" in msg:
            return {}, f"{src['name']} 正在运行并独占了 Cookies 文件，请先退出该客户端再导入"
        return {}, f"读取失败：{msg[:80]}"
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)

    out: Dict[str, str] = {}
    for name, host, enc, plain in rows:
        v = (plain or "").strip()
        if not v and enc:
            v = _decrypt(key, enc, host)
        v = (v or "").strip()
        if v:
            # 同名 cookie 取第一个（.doubao.com 优先于 www.doubao.com 之外的子域）
            out.setdefault(name, v)
    return out, ""


# ══ ③ 导入 ════════════════════════════════════════════════════════

def scan() -> Dict[str, Any]:
    """只探测不导入，给前端列出来让用户勾选。"""
    ok, why = supported()
    if not ok:
        return {"ok": False, "error": why, "sources": []}
    srcs = discover_sources()
    out = []
    for s in srcs:
        ck, err = _read_cookies(s)
        has_login = all(k in ck for k in _REQUIRED)
        out.append({
            "kind": s["kind"],
            "name": s["name"],
            "path": s["path"],
            "logged_in": has_login,
            "cookie_count": len(ck),
            "uid": (ck.get("multi_sids", "").split("%3A")[0] or "")[:24],
            # 有错误就给出来（例如「客户端在运行，请先退出」）
            "error": err,
        })
    return {"ok": True, "sources": out}


def _uid_of(cookies: Dict[str, str]) -> str:
    """从 multi_sids（`uid%3Asid`）里取 uid，用于判断「是不是同一个账号」。"""
    ms = str(cookies.get("multi_sids") or "")
    return ms.split("%3A")[0] if "%3A" in ms else ""


def _existing_uid_map(pool, session_file_fn) -> Dict[str, str]:
    """扫已有账号的 session 文件，建 uid → account_id 的映射。

    ⚠️ 为什么要去重（用户 2026-11-17）：
       本机「豆包」和「豆包工作版」往往是**同一个豆包账号**，
       一次点「导入」就给账号池塞了两个一模一样的账号 →
       轮换时等于只有 1 个号（还白白多占一个 accNN 名额）。
       同一个 uid 只保留一个账号，重复导入时**只刷新它的登录状态**。
    """
    out: Dict[str, str] = {}
    try:
        for acc in getattr(pool, "accounts", []):
            try:
                sp = Path(session_file_fn(acc.id))
                if not sp.exists():
                    continue
                data = json.loads(sp.read_text(encoding="utf-8"))
                uid = _uid_of((data.get("cookies") or {}))
                if uid:
                    out[uid] = acc.id
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return out


def import_source(
    src: Dict[str, Any],
    pool,
    session_file_fn,
    existing: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """把一个源导入成账号（写 session 文件 + 加进账号池）。

    `pool` 是 AccountPool，`session_file_fn(account_id)` 返回该账号的 session 路径。
    """
    ck, err = _read_cookies(src)
    if err:
        return {"ok": False, "name": src["name"], "error": err}
    if not all(k in ck for k in _REQUIRED):
        return {"ok": False, "name": src["name"],
                "error": "这个源没有豆包登录态（缺少 sessionid），请先在该客户端/浏览器里登录豆包"}

    # 只保留需要的 cookie，体积小一半且更干净
    keep = {k: v for k, v in ck.items() if k in _WANTED or k in _REQUIRED}
    payload = {
        "cookies": keep,
        # params 留最小集：doubao2api 对 device_id / fp 都有内置默认值
        "params": {"device_id": ck.get("s_v_web_id", "")[:0] or ""},
    }
    payload["params"] = {k: v for k, v in payload["params"].items() if v}

    # ── 去重：同一个豆包账号（uid 相同）只保留一个 ──
    uid = _uid_of(ck)
    prior = (existing or {}).get(uid) if uid else None
    if prior:
        # 已经导入过 → 只把最新的 cookie 写回去（刷新登录态），不新建账号
        try:
            dest = Path(session_file_fn(prior))
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "name": src["name"], "error": f"刷新 session 失败：{exc}"}
        return {
            "ok": True, "account_id": prior, "name": src["name"],
            "cookie_count": len(keep), "updated": True,
            "has_ms_token": "msToken" in keep,
        }

    # 昵称先用来源名，导入后由 refresh-nicknames 覆盖成真实昵称
    label = f"{src['name']}"
    try:
        acc = pool.add_account(nickname=label)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "name": src["name"], "error": f"加入账号池失败：{exc}"}

    try:
        dest = Path(session_file_fn(acc.id))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "name": src["name"], "error": f"写入 session 失败：{exc}"}

    return {
        "ok": True,
        "account_id": acc.id,
        "name": src["name"],
        "cookie_count": len(keep),
        "has_ms_token": "msToken" in keep,
    }


def import_all(pool, session_file_fn, only: Optional[List[str]] = None) -> Dict[str, Any]:
    """批量导入。`only` 传要导入的 path 列表（不传=全部已登录的）。"""
    ok, why = supported()
    if not ok:
        return {"ok": False, "error": why, "results": []}
    results = []
    existing = _existing_uid_map(pool, session_file_fn)
    seen_uids: Dict[str, str] = {}
    for s in discover_sources():
        if only and s["path"] not in only:
            continue
        r = import_source(s, pool, session_file_fn, existing)
        # 同一批里多个源指向同一个 uid → 只保留第一个（避免自己内部重复）
        if r.get("ok"):
            ck, _ = _read_cookies(s)
            uid = _uid_of(ck)
            if uid:
                if uid in seen_uids:
                    r = {**r, "skipped": True, "reason": "与前面的来源是同一个豆包账号"}
                else:
                    seen_uids[uid] = r.get("account_id", "")
        results.append(r)
    return {
        "ok": True,
        "imported": sum(1 for r in results if r.get("ok")),
        "total": len(results),
        "results": results,
    }
