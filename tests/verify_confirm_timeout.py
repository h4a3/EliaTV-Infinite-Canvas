# -*- coding: utf-8 -*-
"""回归：「等你确认」太久必须**自动取消并释放账号**（用户 2026-10-24）。

用户原话：「超过一段时间没有确认生成就自动取消，不要占用」。

背景（真实事故）：一条卡在「⏸ 等你确认」的任务把 acc02 **占了 8 分钟以上**，
后面提交的任务全卡在「可用账号正被另一个任务占用，排队等待中…」。
豆包要求确认参数时任务会一直挂着等，而它一直占着账号槽位。

本测试**不需要真豆包**：直接构造一个「10 分钟前就被钉住」的任务，
调 `_heartbeat` 看它是否会：
  ① 置 `cancelled`
  ② `gen_task.cancel()`
  ③ 给出**具体原因**（不是笼统的「已取消生成」）
"""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from backend.hub import runner as R  # noqa: E402

ok = True


def check(label, cond, extra=""):
    global ok
    print(f"   {label} {'✓' if cond else '✗'} {extra}")
    if not cond:
        ok = False


print("① 常量与字段")
check("CONFIRM_TIMEOUT_SEC 已定义且是正数",
      isinstance(getattr(R, "CONFIRM_TIMEOUT_SEC", None), (int, float))
      and R.CONFIRM_TIMEOUT_SEC > 0,
      f"{getattr(R, 'CONFIRM_TIMEOUT_SEC', None)}s")
print(f"   当前阈值：{int(R.CONFIRM_TIMEOUT_SEC // 60)} 分钟")


async def scenario(pinned_ago: float, gen_after: float = 0.4):
    """造一个「pinned_ago 秒前被钉住」的任务，跑心跳。

    ⚠️ 生成协程要**自己结束**（heartbeat 只在 gen_task.done() 时退出循环），
       否则没超时的那条会一直挂着 —— 我第一次就是在这里卡死的。
    """
    task = R.Task(id="t_timeout", prompt="测试")
    task._pinned_msg = True
    task._pinned_at = time.time() - pinned_ago

    async def gen():
        await asyncio.sleep(gen_after)

    gt = asyncio.create_task(gen())
    # ⚠️ 心跳只在 self 之外用到 task/gen_task/account_id —— 传 None 当 self 即可
    await asyncio.gather(gt, R.TaskRunner._heartbeat(None, task, "acc01", gt),
                         return_exceptions=True)
    return task, gt


async def main():
    # 让心跳立刻进第二轮（否则要等一个完整心跳周期）
    R.HEARTBEAT_SEC = 0.05

    print("\n② 已等确认超过阈值 → 自动取消")
    task, gt = await asyncio.wait_for(
        scenario(R.CONFIRM_TIMEOUT_SEC + 5, gen_after=5), timeout=10)
    check("任务被标记 cancelled", task.cancelled is True)
    check("生成协程被 cancel", gt.cancelled() or gt.cancelling() > 0,
          f"cancelled={gt.cancelled()}")
    reason = getattr(task, "_cancel_reason", "")
    check("给出了具体原因（含「确认」字样）", "确认" in reason, repr(reason[:60]))
    try:
        gt.cancel()
    except Exception:  # noqa: BLE001
        pass

    print("\n③ 没超时 → 不能被取消")
    task2, gt2 = await asyncio.wait_for(scenario(5), timeout=10)
    check("仍在等待（未取消）", task2.cancelled is False, f"cancelled={task2.cancelled}")
    gt2.cancel()
    try:
        await gt2
    except asyncio.CancelledError:
        pass


asyncio.run(main())

print("\n" + "=" * 46)
print("全部通过 ✓" if ok else "有失败项 ✗")
sys.exit(0 if ok else 1)
