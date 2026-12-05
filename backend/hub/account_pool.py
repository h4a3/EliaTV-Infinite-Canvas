# -*- coding: utf-8 -*-
"""
多账号池与风控调度。

设计目标：把「多豆包账号轮换白嫖免费额度」的账号风险治理做成代码规则——

1. 额度管理   每账号每日生成次数限额，达到即自动换号，不硬顶触发平台限流；
2. 请求节流   同一账号两次请求强制间隔 + 随机抖动，避免机器化突发流量；
3. 风控熔断   触发验证码/连续失败立即隔离冷却，期间绝不再调度该账号；
4. 独立会话   每账号独立会话文件与隔离目录，互不串号、互不连坐；
5. 故障可恢复 冷却到期自动回归，支持人工解禁。

所有账号的 doubao2api 客户端都在 hub 进程内运行（进程内多客户端），
不再采用"每账号一个服务实例"的端口分配方案。
"""
from __future__ import annotations

import json
import os
import random
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from .config import (
    ACCOUNTS_DB,
    ACCOUNTS_DIR,
    CAPTCHA_COOLDOWN_HOURS,
    DAILY_IMAGE_QUOTA,
    DAILY_VIDEO_QUOTA,
    FAIL_COOLDOWN_HOURS,
    FAIL_QUARANTINE_THRESHOLD,
    MIN_INTERVAL_SEC,
    QUOTA_RESERVE,
    account_dir,
    session_file,
)

# 账号状态机
STATUS_ACTIVE = "active"          # 可调度
STATUS_QUARANTINE = "quarantine"  # 风控冷却中（到期自动恢复）
STATUS_DISABLED = "disabled"      # 手动停用


def _now() -> datetime:
    return datetime.now(timezone.utc).astimezone()


# ── 「冤案」识别：这些隔离原因根本不是账号的问题 ───────────────────────────
# ⚠️⚠️ 用户 2026-10-21「两个视频都生成不出来」的直接原因之一：
#   豆包限流时会回**纯文本**而不是 JSON，解析后拿到 str → 后续 `.get()` 抛
#   `AttributeError: 'str' object has no attribute 'get'`。
#   这个异常被通用兜底 `report_failure()` 计入「连续失败」，
#   三连之后 acc01 被**隔离 2 小时**（cooldown_reason 写着这个类型错误）。
#   而限流本身是短暂的、且代码侧已经修好（`_extract_plain_text_error`），
#   账号却还在坐牢 —— 两个 worker 只剩一个能用，第二个视频任务永远等不到账号。
# ✅ 凡是「我们自己代码的类型/解析错误」导致的隔离，一律视为冤案，
#    sweep 时立即解封（sweep 在每次 pick_account/snapshot 时都会跑）。
_BOGUS_QUARANTINE_MARKERS = (
    "has no attribute",           # AttributeError
    "not subscriptable",          # TypeError: 'x' object is not subscriptable
    "string indices must be integers",
    "unexpected keyword argument",
    "KeyError",
    "NoneType",
)


def _is_bogus_quarantine(reason: str) -> bool:
    """隔离原因是「我们自己的代码 bug」而不是账号/平台问题时返回 True。"""
    r = (reason or "").lower()
    return any(m.lower() in r for m in _BOGUS_QUARANTINE_MARKERS)


def _today() -> str:
    return date.today().isoformat()


def _iso(dt: datetime) -> str:
    return dt.isoformat()


@dataclass
class Account:
    id: str
    nickname: str
    status: str = STATUS_ACTIVE
    quota_used: int = 0          # 当日已用次数（**视频**，每次 1）
    quota_date: str = _today()
    quota_limit: int = DAILY_VIDEO_QUOTA
    # ⚠️ 图片的额度**必须和视频分开计数**（2026-10-17 修）：
    # 原来共用一套 quota，而生图与生视频都 `cost=1`，于是生图会把
    # 「每日视频额度」吃掉 → 工作台提前判死账号 → 报「没有可用且已登录的豆包账号」，
    # 可豆包那边明明还能正常生图。
    img_quota_used: int = 0      # 当日已用次数（**图片**）
    img_quota_date: str = _today()
    img_quota_limit: int = DAILY_IMAGE_QUOTA
    min_interval_sec: int = MIN_INTERVAL_SEC
    cooldown_until: str = ""
    cooldown_reason: str = ""
    consecutive_failures: int = 0
    total_used: int = 0
    last_used_at: str = ""
    created_at: str = field(default_factory=lambda: _iso(_now()))
    note: str = ""

    def _kind_fields(self, kind: str):
        """返回 (used, limit) —— kind 取 'image' 时走图片额度，否则走视频额度。"""
        if kind == "image":
            return self.img_quota_used, self.img_quota_limit
        return self.quota_used, self.quota_limit

    def _kind_date(self, kind: str) -> str:
        return self.img_quota_date if kind == "image" else self.quota_date

    def quota_remaining(self, kind: str = "video") -> int:
        used, limit = self._kind_fields(kind)
        if self._kind_date(kind) != _today():
            return limit          # 跨天自动回满
        return max(0, limit - used)

    def in_cooldown(self) -> bool:
        if not self.cooldown_until:
            return False
        try:
            until = datetime.fromisoformat(self.cooldown_until)
        except ValueError:
            return False
        return _now() < until

    def available(self, kind: str = "video") -> bool:
        """是否可参与调度：启用、不在冷却、当日还有余量。
        ⚠️ `kind` 必须传：图片的可用性和视频是两套额度，传错会互相误伤。"""
        return (
            self.status == STATUS_ACTIVE
            and not self.in_cooldown()
            and self.quota_remaining(kind) > QUOTA_RESERVE
        )

    def logged_in(self) -> bool:
        """该账号是否已有可用会话文件。"""
        return session_file(self.id).exists()


class AccountPool:
    """线程安全的账号池，状态持久化到 accounts.json。"""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else ACCOUNTS_DB
        self._lock = threading.RLock()
        self.accounts: List[Account] = []
        self._load()

    # -- 持久化 ------------------------------------------------------------

    def _load(self) -> None:
        if not self.db_path.exists():
            self.accounts = []
            return
        try:
            raw = json.loads(self.db_path.read_text(encoding="utf-8"))
            self.accounts = [Account(**item) for item in raw.get("accounts", [])]
        except Exception:
            self.accounts = []

    def _save(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.db_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {"accounts": [asdict(a) for a in self.accounts]},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        os.replace(tmp, self.db_path)

    # -- 增删改 ------------------------------------------------------------

    def add_account(
        self,
        nickname: str = "",
        quota_limit: int = DAILY_VIDEO_QUOTA,
        min_interval_sec: int = MIN_INTERVAL_SEC,
        note: str = "",
    ) -> Account:
        with self._lock:
            idx = 1
            taken = {a.id for a in self.accounts}
            while f"acc{idx:02d}" in taken:
                idx += 1
            acc = Account(
                id=f"acc{idx:02d}",
                nickname=nickname or f"账号{idx}",
                quota_limit=quota_limit,
                min_interval_sec=min_interval_sec,
                note=note,
            )
            account_dir(acc.id).mkdir(parents=True, exist_ok=True)
            self.accounts.append(acc)
            self._save()
            return acc

    def remove_account(self, account_id: str) -> bool:
        with self._lock:
            before = len(self.accounts)
            self.accounts = [a for a in self.accounts if a.id != account_id]
            if len(self.accounts) < before:
                self._save()
                return True
            return False

    def set_status(self, account_id: str, status: str) -> bool:
        with self._lock:
            acc = self.get(account_id)
            if not acc:
                return False
            acc.status = status
            if status == STATUS_ACTIVE:
                acc.cooldown_until = ""
                acc.cooldown_reason = ""
                acc.consecutive_failures = 0
            self._save()
            return True

    def rename(self, account_id: str, nickname: str) -> bool:
        with self._lock:
            acc = self.get(account_id)
            if not acc or not nickname.strip():
                return False
            acc.nickname = nickname.strip()
            self._save()
            return True

    def get(self, account_id: str) -> Optional[Account]:
        with self._lock:
            for acc in self.accounts:
                if acc.id == account_id:
                    return acc
            return None

    # -- 调度 --------------------------------------------------------------

    def _acc_sort_key(self, account_id: str):
        """按账号编号自然排序：acc01, acc02, ..., acc10。"""
        return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", account_id)]

    def pick_account(self, exclude_busy: Optional[set] = None,
                     kind: str = "video") -> Optional[Account]:
        """选出下一个可用账号：按 acc01→acc02→… 的顺序调用。
        ⚠️ `kind` 必须传：生图看图片额度、生视频看视频额度，两套独立。

        ⚠️ 先 `sweep()` 自愈：调度前必须让「冷却到期 / 冤案隔离」的账号回到可用池，
        否则一个被误隔离的账号要等到用户在界面上刷新账号列表才恢复
        （`sweep` 原来只挂在 `snapshot()` 里）——用户看到的就是「明明有俩号，
        却一直说没有可用账号」。RLock 可重入，这里加锁是安全的。
        """
        with self._lock:
            self.sweep()
            exclude = exclude_busy or set()
            candidates = [
                a for a in self.accounts
                if a.available(kind) and a.id not in exclude and a.logged_in()
            ]
            if not candidates:
                return None
            candidates.sort(key=lambda a: self._acc_sort_key(a.id))
            return candidates[0]

    def next_wait_seconds(self, busy: Optional[set] = None) -> float:
        """若当前无可用账号，返回最近的恢复等待秒数（供前端提示）。"""
        return self.describe_wait(busy)[0]

    def describe_wait(self, busy: Optional[set] = None) -> tuple:
        """当前「无可用账号」到底在等什么 → (需要等的秒数, 原因码)。

        原因码：
          ``busy``       —— 有可用账号，但**正被别的任务占用**（并发额度已满）
          ``cooldown``   —— 账号在冷却（限流/失败）
          ``quarantine`` —— 账号被隔离，等隔离到期
          ``quota``      —— 今日额度用尽，等次日 0 点
          ``nologin``    —— 一个账号都没登录

        ⚠️⚠️ 用户 2026-10-21 报「视频一直卡着，提示『约 0 分钟后恢复』」：
           旧实现只统计 **active 且非冷却** 的账号：
             · 被隔离的 acc01（quarantine）不算 —— 但它其实会在 2 小时后自愈；
             · 正在跑任务的 acc02 也不算 —— 它是 active、无冷却，于是列表为空；
           → 返回 0.0 → 文案「约 0 分钟后恢复」，等 5 秒后又刷一遍同样的 0 分钟。
           用户看到的是「一直在恢复，却永远不恢复」，完全看不出卡在哪。
        ✅ 现在把「占用中 / 隔离中」都算进来，并给出**原因码**，
           runner 据此说人话（见 runner._run_task 的 1. 选账号）。
        """
        busy = busy or set()
        with self._lock:
            now = _now()
            waits: List[float] = []
            kinds: List[str] = []
            busy_hit = False
            nologin_hit = False
            for acc in self.accounts:
                if acc.status == STATUS_DISABLED:
                    continue
                if acc.status == STATUS_QUARANTINE:
                    # 隔离也会自愈，到期时间必须计入「最早可用时间」
                    try:
                        until = datetime.fromisoformat(acc.cooldown_until)
                        waits.append(max(0.0, (until - now).total_seconds()))
                        kinds.append("quarantine")
                    except (ValueError, TypeError):
                        waits.append(0.0)
                        kinds.append("quarantine")
                    continue
                if acc.in_cooldown():
                    try:
                        until = datetime.fromisoformat(acc.cooldown_until)
                        waits.append(max(0.0, (until - now).total_seconds()))
                        kinds.append("cooldown")
                    except (ValueError, TypeError):
                        pass
                    continue
                if acc.quota_remaining() <= QUOTA_RESERVE:
                    # 额度用尽：等到次日 0 点
                    tomorrow = datetime.combine(
                        date.today(), datetime.min.time(), tzinfo=now.tzinfo
                    )
                    waits.append((tomorrow + timedelta(days=1) - now).total_seconds())
                    kinds.append("quota")
                    continue
                # 还剩下的就是「能用但被占用」——这是并发满了，不是没账号
                if not acc.logged_in():
                    # 没登录的话等多久都没用，必须让用户去扫码
                    nologin_hit = True
                    continue
                if acc.id in busy:
                    busy_hit = True
                else:
                    return 0.0, "ready"
            if busy_hit:
                # 占用中的账号随时会空出来，别报「几分钟」，就等 5~10 秒再看
                return 5.0, "busy"
            if nologin_hit and not waits:
                return 0.0, "nologin"
            if not waits:
                return 0.0, "nologin"
            i = min(range(len(waits)), key=lambda k: waits[k])
            return waits[i], kinds[i]

    def all_quarantined(self) -> tuple[bool, float]:
        """**所有**可用账号都处于风控隔离 → (是否全员隔离, 最早恢复秒数)。

        ⚠️ 用户 2026-10-23：「确认豆包所有账号处于风控隔离直接提示，不要继续生成等待了」。

        区别于 `describe_wait`：
          · describe_wait 说的是「现在没有**立刻可用**的账号，等的是哪一类原因」，
            其中 quarantine 只是**其中一种**（可能还混着冷却、额度用尽）；
          · 这里问的是「**是不是所有账号都被隔离了**」——
            这种情况下继续排队毫无意义（隔离期长达数小时），
            应该在**提交那一刻**就告诉用户，而不是让任务空转到超时。
        """
        with self._lock:
            now = _now()
            waits: List[float] = []
            total = 0
            for acc in self.accounts:
                if acc.status == STATUS_DISABLED:
                    continue
                total += 1
                if acc.status != STATUS_QUARANTINE:
                    return False, 0.0
                try:
                    until = datetime.fromisoformat(acc.cooldown_until)
                    waits.append(max(0.0, (until - now).total_seconds()))
                except (ValueError, TypeError):
                    waits.append(0.0)
            if not total or not waits:
                return False, 0.0
            return True, min(waits)

    def recommended_delay(self, account_id: str) -> float:
        """调用前的建议等待（节流）：距上次使用的间隔 + 随机抖动。"""
        with self._lock:
            acc = self.get(account_id)
            if not acc or not acc.last_used_at:
                return 0.0
            try:
                last = datetime.fromisoformat(acc.last_used_at)
            except ValueError:
                return 0.0
            elapsed = (_now() - last).total_seconds()
            required = acc.min_interval_sec + random.uniform(0, 30)
            return max(0.0, required - elapsed)

    # -- 事件上报 ------------------------------------------------------------

    def report_success(self, account_id: str, cost: int = 1, kind: str = "video") -> None:
        with self._lock:
            acc = self.get(account_id)
            if not acc:
                return
            if kind == "image":
                if acc.img_quota_date != _today():
                    acc.img_quota_date = _today()
                    acc.img_quota_used = 0
                acc.img_quota_used += cost
            else:
                if acc.quota_date != _today():
                    acc.quota_date = _today()
                    acc.quota_used = 0
                acc.quota_used += cost
            acc.total_used += 1
            acc.consecutive_failures = 0
            acc.last_used_at = _iso(_now())
            self._save()

    def mark_quota_exhausted(self, account_id: str, reason: str = "",
                             kind: str = "video") -> None:
        """标记「今日额度/次数已用完」，本号当天不再参与调度。

        ⚠️ 用 `quota_used` 顶到上限实现，而不是新增一个 `quota_exhausted` 字段：
        `available()` / `quota_remaining()` / `pick_account()` / `next_wait_seconds()`
        都读 `quota_used`，这样**一处改动、整条链路自动生效**，不必改五个方法；
        次日 `quota_date` 变化时 `quota_remaining()` 自动回到满额，也不用写恢复逻辑。

        ⚠️ `kind` 决定顶哪一个计数器：豆包拒绝生图时顶图片额度，
           拒绝生视频时顶视频额度 —— 否则会连带把另一种能力一起废掉。
        """
        with self._lock:
            acc = self.get(account_id)
            if not acc:
                return
            if kind == "image":
                if acc.img_quota_date != _today():
                    acc.img_quota_date = _today()
                    acc.img_quota_used = 0
                acc.img_quota_used = max(acc.img_quota_used, acc.img_quota_limit)
            else:
                if acc.quota_date != _today():
                    acc.quota_date = _today()
                acc.quota_used = max(acc.quota_used, acc.quota_limit)
            acc.cooldown_until = ""
            acc.cooldown_reason = reason or "今日额度已用尽"
            self._save()

    def report_failure(self, account_id: str, reason: str = "") -> None:
        with self._lock:
            acc = self.get(account_id)
            if not acc:
                return
            acc.consecutive_failures += 1
            if acc.consecutive_failures >= FAIL_QUARANTINE_THRESHOLD:
                self._quarantine(
                    acc,
                    hours=FAIL_COOLDOWN_HOURS,
                    reason=f"连续失败{acc.consecutive_failures}次: {reason}",
                )
            self._save()

    def report_soft_cooldown(self, account_id: str, minutes: float = 15.0,
                             reason: str = "限流") -> None:
        """短期冷却：**不累计失败次数**，因此不会把账号打进「隔离」。

        ⚠️⚠️ 2026-10-21 用户：「账号1 可以正常生成，为什么提示风控了？」
           实测豆包对自动化请求回的是 `710022002 block / 当前服务访问频繁`，
           真实原因往往是**近 7 天额度用尽**，但文案统一叫「访问频繁」。
           旧逻辑走 `report_failure()` → 连续 3 次 → 达到阈值 → **隔离 2 小时**，
           界面上就显示成「风控/隔离」，看起来像账号被封了。
           ✅ 限流/额度这类**平台侧节流**只做短冷却：不涨失败计数、不隔离，
              过一会儿自动回到可用池。
        """
        with self._lock:
            acc = self.get(account_id)
            if not acc:
                return
            acc.cooldown_until = _iso(_now() + timedelta(minutes=minutes))
            acc.cooldown_reason = reason
            self._save()

    def mark_quota_until(self, account_id: str, until_iso: str, reason: str) -> None:
        """额度用尽到**指定时刻**（豆包会明确说「预计 X 月 X 日 HH:MM 恢复」）。"""
        with self._lock:
            acc = self.get(account_id)
            if not acc:
                return
            acc.cooldown_until = until_iso
            acc.cooldown_reason = reason
            self._save()

    def report_captcha(self, account_id: str) -> None:
        """触发平台风控（验证码 710022004 等）：立即隔离。"""
        with self._lock:
            acc = self.get(account_id)
            if not acc:
                return
            self._quarantine(acc, hours=CAPTCHA_COOLDOWN_HOURS, reason="触发平台风控")
            self._save()

    def _quarantine(self, acc: Account, hours: float, reason: str) -> None:
        acc.status = STATUS_QUARANTINE
        acc.cooldown_until = _iso(_now() + timedelta(hours=hours))
        acc.cooldown_reason = reason

    # -- 自愈：冷却到期自动恢复 ------------------------------------------------

    def sweep(self) -> None:
        with self._lock:
            changed = False
            for acc in self.accounts:
                if acc.status == STATUS_QUARANTINE and (
                    not acc.in_cooldown() or _is_bogus_quarantine(acc.cooldown_reason)
                ):
                    acc.status = STATUS_ACTIVE
                    acc.cooldown_until = ""
                    acc.cooldown_reason = ""
                    acc.consecutive_failures = 0
                    changed = True
                # 跨天重置额度（视频 + 图片两套都要重置）
                if acc.quota_date != _today():
                    acc.quota_date = _today()
                    acc.quota_used = 0
                    changed = True
                if acc.img_quota_date != _today():
                    acc.img_quota_date = _today()
                    acc.img_quota_used = 0
                    changed = True
            if changed:
                self._save()

    # -- 视图 ----------------------------------------------------------------

    def snapshot(self) -> List[dict]:
        with self._lock:
            self.sweep()
            out = []
            for acc in self.accounts:
                item = asdict(acc)
                item["quota_remaining"] = acc.quota_remaining()
                item["available"] = acc.available()
                # 生图走**独立的**图片额度：不能和视频共用一套，
                # 否则生图会把视频额度吃光（用户实测：豆包明明能生图，
                # 工作台却报「没有可用且已登录的豆包账号」）。
                item["img_quota_remaining"] = acc.quota_remaining("image")
                item["img_available"] = acc.available("image")
                item["logged_in"] = acc.logged_in()
                out.append(item)
            return out


def throttle_sleep(seconds: float) -> None:
    """同步节流等待（在 worker 线程/任务中调用）。"""
    if seconds > 0:
        time.sleep(seconds)
