# -*- coding: utf-8 -*-
"""account_pool 单元测试（不联网，只验证调度与风控规则）。"""
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from hub.account_pool import AccountPool, STATUS_QUARANTINE, STATUS_ACTIVE  # noqa: E402
from hub.config import session_file  # noqa: E402


def _fake_login(account_id: str) -> None:
    """给账号造一个会话文件（仅测调度逻辑，不联网）。"""
    sf = session_file(account_id)
    sf.parent.mkdir(parents=True, exist_ok=True)
    sf.write_text('{"cookies": {"sessionid": "test"}, "params": {}}', encoding="utf-8")


def run():
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "accounts.json"
    pool = AccountPool(db_path=db)
    # 把账号数据与会话文件都放进临时目录，避免污染真实 accounts/
    import hub.config as cfg
    cfg.ACCOUNTS_DIR = tmp / "accounts"
    import hub.account_pool as ap
    ap.session_file = lambda aid: cfg.ACCOUNTS_DIR / aid / ".doubao_session.json"

    # 1. 添加账号
    a1 = pool.add_account("测试一号", quota_limit=3, min_interval_sec=0)
    a2 = pool.add_account("测试二号", quota_limit=3, min_interval_sec=0)
    assert a1.id == "acc01" and a2.id == "acc02"
    _fake_login(a1.id); _fake_login(a2.id)
    print("[1] 添加账号 OK")

    # 2. 调度选择：余量相同选最久未用
    pick = pool.pick_account()
    assert pick is not None and pick.id == "acc01"
    print("[2] 调度选择 OK")

    # 3. 成功上报：额度扣减、换号
    # ⚠️ 2026-10-21 修正断言的边界：`config.QUOTA_RESERVE` 现在是 **0**（不保留余量），
    #   所以「剩 1 次」仍然可用，要**用满 3 次**才会被排除。
    #   这里断言的是「额度扣减 + 用尽后自动换号」这个行为，与保留量无关。
    pool.report_success("acc01")
    pool.report_success("acc01")
    acc1 = pool.get("acc01")
    assert acc1.quota_used == 2
    pool.report_success("acc01")          # 第 3 次 → 余量 0
    assert acc1.quota_remaining() == 0
    pick2 = pool.pick_account()
    assert pick2 is not None and pick2.id == "acc02", f"换号失败: {pick2.id if pick2 else None}"
    print("[3] 额度扣减 + 自动换号 OK")

    # 4. 风控熔断：验证码立即隔离
    pool.report_captcha("acc02")
    acc2 = pool.get("acc02")
    assert acc2.status == STATUS_QUARANTINE and acc2.in_cooldown()
    assert pool.pick_account() is None, "全部隔离后应无可用账号"
    wait = pool.next_wait_seconds()
    assert wait > 0
    print(f"[4] 风控熔断 OK（隔离中，最近恢复等待 {wait/3600:.1f}h）")

    # 5. 连续失败隔离
    a3 = pool.add_account("测试三号", quota_limit=3, min_interval_sec=0)
    _fake_login(a3.id)
    for i in range(3):
        pool.report_failure(a3.id, f"网络错误{i}")
    acc3 = pool.get(a3.id)
    assert acc3.status == STATUS_QUARANTINE and "连续失败" in acc3.cooldown_reason
    print("[5] 连续失败隔离 OK")

    # 6. 冷却到期自动恢复（手动把到期时间改到过去）
    acc2.cooldown_until = (datetime.now(timezone.utc).astimezone() - timedelta(hours=1)).isoformat()
    pool._save()
    pool.sweep()
    acc2b = pool.get("acc02")
    assert acc2b.status == STATUS_ACTIVE and not acc2b.in_cooldown()
    assert pool.pick_account() is not None
    print("[6] 冷却自动恢复 + 回归调度 OK")

    # 7. 手动停用与解禁
    pool.set_status("acc02", "disabled")
    assert pool.get("acc02").status == "disabled"
    pool.set_status("acc02", STATUS_ACTIVE)
    assert pool.get("acc02").status == STATUS_ACTIVE
    print("[7] 手动停用/解禁 OK")

    # 8. 持久化：重新加载数据不丢
    pool2 = AccountPool(db_path=db)
    assert len(pool2.accounts) == 3
    assert pool2.get("acc01").quota_used == 3
    print("[8] 持久化重载 OK")

    # 9. 节流建议
    pool.report_success("acc01")
    assert pool.recommended_delay("acc01") >= 0
    print("[9] 节流建议 OK")

    # 10. 冤案隔离自动解封（2026-10-21 用户报「两个视频都生成不出来」）
    #     `'str' object has no attribute 'get'` 是我们自己的解析 bug（豆包限流回纯文本），
    #     旧逻辑把它算成账号失败 → 三连隔离 2 小时 → 直接把一个号废掉。
    a4 = pool.add_account("测试四号", quota_limit=3, min_interval_sec=0)
    _fake_login(a4.id)
    for _ in range(3):
        pool.report_failure(a4.id, "'str' object has no attribute 'get'")
    acc4 = pool.get(a4.id)
    assert acc4.status == STATUS_QUARANTINE
    assert acc4.in_cooldown(), "隔离应仍然在冷却期内"
    pool.sweep()   # sweep 在每次 snapshot/pick 时都会自动跑 → 立即解封
    acc4b = pool.get(a4.id)
    assert acc4b.status == STATUS_ACTIVE, f"冤案隔离应被自动解除，实际 {acc4b.status}"
    assert acc4b.consecutive_failures == 0
    print("[10] 代码 bug 导致的误隔离自动解除 OK")

    # 11. 「等什么」要说清楚（原来恒返回 0 → 文案「约 0 分钟后恢复」）
    a5 = pool.add_account("测试五号", quota_limit=3, min_interval_sec=0)
    _fake_login(a5.id)
    # 11a. 全部隔离 → 必须给出 quarantine 原因和 >0 的等待
    for a in list(pool.accounts):
        pool.report_captcha(a.id)
    secs, kind = pool.describe_wait()
    assert kind == "quarantine" and secs > 0, f"应报隔离, 实际 {kind} {secs}"
    # 11b. 全部恢复成可用，但都被「正在跑的任务」占着 → busy（而不是「0 分钟后恢复」）
    for a in pool.accounts:
        a.status = STATUS_ACTIVE
        a.cooldown_until = ""
        a.cooldown_reason = ""
        a.consecutive_failures = 0
    usable = {a.id for a in pool.accounts if a.available() and a.logged_in()}
    assert usable, "测试前置：应至少有一个可用账号"
    secs2, kind2 = pool.describe_wait(busy=usable)
    assert kind2 == "busy", f"账号被占用应报 busy, 实际 {kind2}"
    print(f"[11] 等待原因分类 OK（隔离 → {kind}/{secs/3600:.1f}h；占用 → {kind2}）")

    print("\n全部 11 项自测通过 ✓")


if __name__ == "__main__":
    run()
