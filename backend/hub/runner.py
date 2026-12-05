# -*- coding: utf-8 -*-
"""生成流水线：任务队列 + 账号调度 + 视频生成 + 去水印落盘。

每个任务经过这些步骤（每步都写实时日志）：
  创建任务 → 选账号 → 上传参考图 → 提交生成 → 心跳等待 →
  拿视频地址 → 去水印兜底 → 下载保存 → 完成

对 doubao2api 的复用方式：进程内直接调 DoubaoChatClient，
但 generate_video 请求构造部分由本模块重写（generate_video_ex），
以支持：时长参数（5s/10s）、多参考图附件、生成结果 vid 捕获。
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from .account_pool import AccountPool
from .config import (
    DOUBAO2API_DIR,
    DURATION_FIELD,
    HEARTBEAT_SEC,
    LOGS_DIR,
    MAX_IMAGE_ATTACHMENTS,
    OUTPUT_DIR,
    TMP_DIR,
    VIDEO_EXTRACT_FRAMES,
    VIDEO_MODEL,
    VIDEO_TIMEOUT,
    account_dir,
)
from .diag import diagnose_exception, diagnose_no_video, emit_diagnosis
from .logs import log_hub
from .net import is_connect_stage_error, is_network_error, run_with_retry
from .nomark import decode_b64_url, download_video, fetch_original_url_by_vid
from .video_v2 import (
    AUTHORIZATION_STATEMENT,
    FACE_STATEMENT,
    V2SubmitError,
    _find_latest_conversation,
    fetch_aispace_original,
    poll_video_v2,
    refresh_doubao_version,
    submit_v2,
)

PROJECT_TOOLS = DOUBAO2API_DIR.parent / "tools"

if str(DOUBAO2API_DIR) not in sys.path:
    sys.path.insert(0, str(DOUBAO2API_DIR))

from doubao2api.client import DoubaoChatClient, DoubaoChatError  # noqa: E402
from doubao2api.client import GeneratedVideo, VideoGenerationResult  # noqa: E402

# 触发风控/封禁语义的错误关键字（出现即隔离账号）
# ⚠️ **「频繁」已从这里移除**（2026-10-16 修）：它同时也是**限流**的特征
#    （"访问频繁" / "操作频繁" 属于 429 类，不是账号被封）。
#    以前混在这里 → 撞一次限流就把账号**隔离 CAPTCHA_COOLDOWN_HOURS（数小时）**，
#    而限流只需短暂冷却 + 换个账号。结果：一次限流废掉一个号。
#    现在限流走 `_is_rate_limited()` → report_failure → 自动换号。
_RISK_KEYWORDS = ("710022004", "验证码", "captcha", "安全验证")

# 限流特征：应当**冷却当前账号并换下一个**，而不是原账号重试（越重试越封）
# ⚠️ 关键字要覆盖中文各种说法（实测豆包会回「操作**太**频繁」这种带修饰词的），
#    漏一个就会退化成「任务直接失败」。
_RATE_LIMIT_KEYWORDS = ("频繁", "710022002", "too many requests",
                        "rate limit", "rate-limit", "429")


# 额度/次数用尽：换下一个账号（不是限流、不是风控）
_QUOTA_EXHAUSTED_KEYWORDS = (
    "今日生成次数已达上限", "次数已达上限", "今日次数已用完", "额度已用尽",
    "额度用尽", "已达每日上限", "每日上限", "超出免费额度", "免费额度已用完",
    "剩余次数", "次数不足", "quota",
)

# 需要人工在豆包网页里确认参数：不是错误，任务还在跑
_NEEDS_CONFIRM_KEYWORDS = (
    "请先确认", "确认后我再开始", "请确认以下", "确认以下参数",
    "开始生成视频", "确认后开始",
)

# ── 等账号的总时长上限 ────────────────────────────────────────────────────
# ⚠️⚠️ 用户 2026-10-21「两个视频都生成不出来」的第二个卡点：
#   选账号那个 `while acc is None` 是**无上限**的。
#   一旦「唯一的可用账号被另一个任务占着」+「另一个账号在被隔离」，
#   第二个任务就会无限排队：节点上「已等待 X 分」一直涨，
#   既不结束也不报错，看起来就是功能坏了。
#   给个上限，到点就失败并告诉用户怎么办（去账号池再加一个号 / 稍后重试）。
MAX_ACCOUNT_WAIT = 20 * 60          # 20 分钟

# 「等你确认」最多等多久（用户 2026-10-24：「超过一段时间没有确认生成就自动取消，不要占用」）。
# ⚠️ 豆包要求确认参数时，任务会**一直挂着等**，而这个任务**占着一个账号槽位**
#    （其他任务只能排队）。实测：一条卡在「等你确认」的任务把 acc02 占了 8 分钟以上，
#    后面提交的任务全在「排队等待可用账号」。
# ✅ 超过这个时长没人点「确定生成」→ 自动取消并**释放账号**，让后面的任务能跑。
CONFIRM_TIMEOUT_SEC = 10 * 60       # 10 分钟

# 「我们自己代码的问题」而不是账号/平台问题的异常特征。
# ⚠️ 这类错误绝不能算到账号头上（会把它打进隔离），也不能只报「生成异常」——
#   用户看到的 `'str' object has no attribute 'get'` 就是典型例子：
#   豆包限流回纯文本 → 解析成 str → 后续 `.get()` 炸 → 账号被隔离 2 小时。
_INTERNAL_ERROR_MARKERS = (
    "has no attribute", "not subscriptable", "string indices must be integers",
    "unexpected keyword argument", "NoneType", "KeyError",
)


def _is_internal_error(msg: str) -> bool:
    """是否是「我们自己的代码/解析 bug」（而不是账号或豆包服务的问题）。"""
    low = (msg or "").lower()
    return any(m.lower() in low for m in _INTERNAL_ERROR_MARKERS)


def _wait_message(kind: str, wait: float) -> str:
    """把「为什么没账号可用」翻译成用户看得懂的一句话。

    ⚠️ 旧文案是「暂无可用账号（额度/风控），约 0 分钟后恢复，继续等待…」：
       `wait` 常常算出 0（因为正在跑任务的账号是 active、无冷却，不计入等待），
       于是这行字反复刷「约 0 分钟后恢复」，用户永远等不到那个「恢复」。
    """
    minutes = max(1, int(round(wait / 60.0))) if wait > 0 else 0
    if kind == "busy":
        return "可用账号正被另一个任务占用，排队等待中…（想同时跑多个视频，可在账号池里再登录一个豆包账号）"
    if kind == "quarantine":
        return f"账号处于风控隔离，约 {minutes} 分钟后自动恢复，继续等待…"
    if kind == "cooldown":
        return f"账号冷却中，约 {minutes} 分钟后恢复，继续等待…"
    if kind == "quota":
        return f"账号今日额度已用尽，约 {minutes} 分钟后（次日 0 点）恢复…"
    if kind == "nologin":
        return "还没有可用的豆包账号：请到「账号池」扫码登录后再试。"
    return "排队等待可用账号…"


def _is_quota_exhausted(msg: str) -> bool:
    """账号当天次数/额度用尽 → 标记额度耗尽，换下一个账号。

    与限流的区别：限流是「等一会儿就好」，额度用尽是「今天这个号废了」，
    对策不同（前者 report_failure 短暂冷却，后者要立刻换号继续跑）。
    """
    low = (msg or "").lower()
    return any(k.lower() in low for k in _QUOTA_EXHAUSTED_KEYWORDS)


def _needs_manual_confirm(msg: str) -> bool:
    """豆包要求先确认参数 —— 这是**正常流程**，不是失败。

    自动回复确认会被判定为人机验证（历史踩坑：账号被风控），
    所以这里只如实提示、**不代填**。
    """
    low = (msg or "").lower()
    return any(k.lower() in low for k in _NEEDS_CONFIRM_KEYWORDS)


def _is_rate_limited(msg: str) -> bool:
    """限流：换账号重试，而不是让任务直接失败。

    与 server.py（生图那条链路）里的 `_is_rate_limited` 保持同一套关键字，
    两边行为一致：生图早就这么做了，生视频这边以前漏了。
    """
    low = (msg or "").lower()
    return any(k in low for k in _RATE_LIMIT_KEYWORDS)


def _unpin_confirm_msg(task: "Task") -> None:
    """解掉「等你确认」这条钉住的提示（用户 2026-10-18）。

    ⚠️ 为什么需要：`_pinned_msg` 一旦置位，心跳就**不再覆盖** message，
       那个「⏸ 等你确认…」会一直挂到任务结束。
       用户在豆包网页回复「开始生成」后，豆包真的开始生成了 ——
       这时必须把提示撤掉、让心跳恢复：
         · 后端 message 回到「已等待 N 秒」；
         · 前端据此判定「不再等确认」→ **进度条解冻**、从冻结处继续加载。
    """
    try:
        task._pinned_at = None          # 解钉 → 不再受「等你确认」超时约束
        # ⚠️ 这一刻才是「豆包真的开始生成」——进度条的计时应该从这儿起算
        #   （用户 2026-10-24：「等到确定给豆包输入开始生成，再开始生成中」）。
        #   也用它来统计**真实生成耗时**，后续据此校准进度条预估。
        task._gen_started_at = time.time()
    except Exception:  # noqa: BLE001
        pass
    if not getattr(task, "_pinned_msg", False):
        # ⚠️ 2026-10-21：自动确认路径下 message 从没被钉过（我们没打「要求确认」
        #   那条 warn），但 `confirmed` 仍然必须置位 —— 前端靠它收起
        #   「打开豆包网页端」按钮，否则按钮会一直挂在进度条后面。
        task.confirmed = True
        return
    task._pinned_msg = False
    task.confirmed = True          # 前端据此隐藏「打开豆包网页端」按钮
    task.message = "已确认，开始生成…"
    log_hub.log(task.message, task_id=task.id, account_id=task.account_id)


def _stream_error_reason(data_str: str) -> str:
    """从 STREAM_ERROR 的报文里提取**报错原因文字**。

    ⚠️⚠️ 用户 2026-10-18 明确要求：「我看到的只需要返回报错原因文字」。
    之前日志里打的是整段原始报文：
        event=STREAM_ERROR · 原始=data: {"error_code":710022002,
                                         "error_msg":"当前服务访问频繁，请稍后重试"}
    一屏都是内部字段和错误码，真正的原因被淹没。
    ✅ 只取 error_msg / message；取不到退回一小段纯文本，再取不到给通用说明。
    """
    try:
        d = json.loads(data_str or "{}")
        if isinstance(d, dict):
            msg = str(d.get("error_msg") or d.get("message") or "").strip()
            if msg:
                return msg[:120]
    except (TypeError, ValueError):
        pass
    txt = (data_str or "").strip()
    if txt and not txt.startswith("{"):
        return txt[:120]
    return "豆包接口返回错误"


def _trace_and_pin(task: "Task", level: str, text: str, account_id: str = "") -> None:
    """视频生成期间的 trace：写日志，并在命中「豆包要求确认」时**钉住提示**。

    ⚠️ 为什么需要 pin：`_heartbeat` 每 10 秒会把 `task.message` 刷成「已等待 N 秒」。
    豆包要求确认时那是一条**关键信息**（用户必须去网页里回复「确认」），
    被心跳冲掉的话画布上就一直显示「生成中」—— 用户等几十分钟才发现根本没开始
    （用户实测报过「一直生成中但没制作出来」）。

    钉住之后，只有「任务真正结束」才解钉（`finally` 里清 `_pinned_msg`）。
    """
    if "要求确认" in text or "手动输入" in text:
        # ⚠️ 文案要**如实**（用户 2026-10-18）：
        #   原来写「已弹出网页」，但自动弹窗**经常失败**（headless=False 起进程了
        #   但窗口没出现），用户根本没看到 → 提示与事实不符，更让人困惑。
        # ✅ 改成「点节点上的『打开豆包网页端』」—— 那是**一定可用**的入口。
        task.message = ("⏸ 等你确认：豆包要求先确认参数才能开始生成。"
                        "请点画布上的「确定生成」按钮，或到「视频日志」里点「确定生成」")
        task._pinned_msg = True
        # 自动取消的计时起点（见 _heartbeat 里的 CONFIRM_TIMEOUT_SEC）
        task._pinned_at = time.time()
        # ⚠️ 不要再传 `level=`：log_hub.log 的 level 是**位置参数**，
        #    同时用关键字再传一次会抛
        #    "log() got multiple values for keyword argument 'level'"（踩过）。
        log_hub.warn(task.message, task_id=task.id, account_id=account_id)
        return
    log_hub.log(text, level=level, task_id=task.id, account_id=account_id)


def _on_confirm_request(task: "Task", text: str) -> None:
    """豆包发来「视频生成参数确认」清单 → 存进任务 + 打进「视频日志」。

    用户 2026-10-21：那份清单（模型/时长/比例/声音/画面方向…）要
    ① 存进 task.confirm_text（前端可查）
    ② 进「视频日志」分类，前端在日志下方显示「核对参数并提交」按钮，
       点击时把这份原文 + 确认语发回豆包，正式开始生成。
    """
    task.confirm_text = text
    # level 用 'video'：主进程 log_bus 会把它映射成 source='视频日志'。
    # ⚠️⚠️ **必须带 canvas_id**（用户 2026-10-23：「视频日志没有任何输出」）：
    #   log_bus._persist 找不到画布就**直接丢弃这条日志**（`if not cid: return`），
    #   而靠 provider_task_id 反查会**慢一拍**（确认卡回来的那一刻本地任务还没写
    #   provider_task_id）→ 日志没了，用户在面板里什么都看不到。
    log_hub.log(text, level="video", task_id=task.id, account_id=task.account_id,
                canvas_id=task.canvas_id)


def _progress_text(elapsed: int) -> str:
    """生成等待中的提示文案，**按已等待时长分段**。

    为什么不一直重复「已等待 N 秒」：文字不变时人眼会判定为界面卡死
    （实测等 240s+ 时用户报「点了取消没反应」）。分段后每一档都是新信息。
    """
    if elapsed < 60:
        return f"豆包生成中…已等待 {elapsed} 秒"
    if elapsed < 120:
        return f"豆包生成中…已等待 {elapsed // 60} 分 {elapsed % 60} 秒（免费队列较慢，仍可取消）"
    if elapsed < 300:
        return f"豆包生成中…已等待 {elapsed // 60} 分钟（高峰期慢，属正常；不想要可点取消）"
    return f"已等待 {elapsed // 60} 分钟，明显超出常理，建议取消后重试或换模型"


_EXTRA_LABEL = {
    "clarity": "清晰度", "audio": "生成音频", "count": "数量",
    "quality": "画质", "background": "背景", "style": "风格",
}


def _one_line(text: str, limit: int = 800) -> str:
    """把多行提示词压成一行（换行 → ｜），日志面板是一行一条，不然会断成好几条。

    ⚠️ 用户 2026-10-21 要能在实时日志里核对「发出去的提示词到底是什么」，
       所以这里**不截断成 40 字**（原来任务创建那行只打 40 字），
       但仍留 800 字上限，防止有人贴几千字把日志刷爆。
    """
    s = " ｜ ".join(x.strip() for x in (text or "").splitlines() if x.strip())
    return s if len(s) <= limit else s[:limit] + f"…（共 {len(s)} 字，已截断）"


def _extra_desc(extra: Optional[dict]) -> str:
    """把胶囊里的其余参数拼成一句日志，例如「清晰度 1080P｜生成音频 开，」。

    空 dict 返回空串 —— 调用方直接接在句子里，不用额外判空。
    """
    if not extra:
        return ""
    parts = []
    for k, v in extra.items():
        if v in ("", None):
            continue
        if isinstance(v, bool):
            v = "开" if v else "关"
        parts.append(f"{_EXTRA_LABEL.get(k, k)} {v}")
    return ("｜".join(parts) + "，") if parts else ""


def _vlog(message: str, task_id: str = "", level: str = "info") -> None:
    """写一条「视频日志」（用户 2026-11-12：「看看哪里还有没有关联上的地方」）。

    视频任务的关键转折（开始 / 完成 / 取消 / 失败）以前只进了 hub 内部日志
    （log_hub，开发者看的），**视频日志面板里看不到** —— 用户只能靠节点上的
    进度条猜发生了什么。这里统一补上，日志面板成为完整流水。
    ⚠️ 必须 try/except：日志写失败绝不能影响生成主流程。
    """
    try:
        from backend import log_bus as _lb
        _lb.publish("视频日志", level, message, task_id=task_id)
    except Exception:  # noqa: BLE001
        pass


@dataclass
class Task:
    id: str
    prompt: str
    # ⚠️ 画布归属：写「视频日志」时直接用它（用户 2026-10-23：视频日志没有任何输出）
    canvas_id: str = ""
    duration: int = 5
    ratio: str = "16:9"
    model: str = "seedance_v2.0"   # 默认 Seedance 2.0 Fast
    mode: str = "image"          # image=文生/图生视频, video=导入视频参考
    auto_confirm: bool = True    # 豆包要求「确认生成」时是否自动确认
    auto_declare: bool = True    # 侵权/真人脸被拒时是否自动声明素材授权并重试
    retry_count: int = 0         # 内容审核自动重试次数（最多 2 次）
    status: str = "queued"       # queued|running|done|failed
    account_id: str = ""
    message: str = ""            # 给前端的一句话状态
    # 置位后心跳不再覆盖 message：用于「卡在某个具体环节」的提示（如等确认），
    # 那条提示比「已等待 N 秒」重要 —— 10 秒就被冲掉的话用户永远看不到。
    _pinned_msg: bool = False
    # 用户已在豆包网页确认过、任务**真正开始生成**了
    # （前端据此把「打开豆包网页端」按钮收起来 —— 用户 2026-10-18）
    confirmed: bool = False
    # 豆包会话 id：等确认时前端要靠它「重新打开网页让用户回复确认」。
    # ⚠️ 之前自动弹窗不保证成功（headless=False 在无桌面/后台会话下可能起不来），
    #    用户点不到就卡死 —— 有这个 id 才能让用户**随时主动**再打开一次。
    conversation_id: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().strftime("%m-%d %H:%M:%S"))
    finished_at: str = ""
    video_file: str = ""         # 相对 output/ 的文件名
    cover_url: str = ""
    video_url: str = ""
    duration_actual: float = 0.0
    error: str = ""
    # ⚠️⚠️ 被豆包拦截的类别（用户 2026-10-21）：'' | 'copyright'（版权/侵权）| 'face'（人脸/肖像）
    #   前端据此在视频节点里复刻豆包那张「生成失败」卡片 + 「返回编辑提示词」按钮。
    blocked_kind: str = ""
    # ⚠️ 用户点了「取消生成」（2026-10-21）：置 true 后心跳会打断生成协程，
    #   不再白等、也不再继续轮询豆包。
    cancelled: bool = False
    # ⚠️ 豆包发来的「视频生成参数确认」清单全文（模型/时长/比例/声音/画面方向…）
    #   → 导入「视频日志」→ 前端「核对参数并提交」按钮把它发回去。
    confirm_text: str = ""
    # 中间产物
    ref_image_paths: List[Path] = field(default_factory=list)
    ref_roles: List[str] = field(default_factory=list)
    import_video_path: Optional[Path] = None
    # 节点参数胶囊里的**其余**参数（清晰度 / 音频 / 数量…）。
    # 约定：**胶囊上选的是什么，就原样传到这里，再原样进豆包 payload 与文本**。
    # 用 dict 而不是逐个加字段：以后界面加参数不用再改一路的签名（漏一处就丢参数）。
    extra: dict = field(default_factory=dict)

    def public(self) -> dict:
        return {
            "id": self.id,
            "prompt": self.prompt[:80],
            "duration": self.duration,
            "ratio": self.ratio,
            "model": self.model,
            "mode": self.mode,
            "auto_confirm": self.auto_confirm,
            "blocked_kind": self.blocked_kind,
            "confirm_text": self.confirm_text,
            "auto_declare": self.auto_declare,
            "status": self.status,
            "account_id": self.account_id,
            "message": self.message,
            "confirmed": self.confirmed,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "video_file": self.video_file,
            "cover_url": self.cover_url,
            "duration_actual": self.duration_actual,
            "ref_image_count": len(self.ref_image_paths),
            "extra": self.extra,
            "error": self.error,
            # 豆包会话 id：前端「等你确认」时用它来重新打开网页
            # （自动弹窗不保证成功，用户要能主动再打开一次）
            "conversation_id": self.conversation_id,
        }


class TaskRunner:
    def __init__(self, pool: AccountPool):
        self.pool = pool
        self.tasks: Dict[str, Task] = {}
        self._queue: "asyncio.Queue[Task]" = asyncio.Queue()
        self._busy: set = set()          # 正在被占用的账号
        self._worker_started = False
        self._client_cache: Dict[str, DoubaoChatClient] = {}

    # -- 任务提交 ----------------------------------------------------------

    async def submit(
        self,
        prompt: str,
        duration: int,
        ratio: str,
        model: str = "seedance_v2.0",
        mode: str = "image",
        auto_confirm: bool = True,
        auto_declare: bool = True,
        ref_image_paths: Optional[List[Path]] = None,
        ref_roles: Optional[List[str]] = None,
        import_video_path: Optional[Path] = None,
        retry_count: int = 0,
        extra: Optional[dict] = None,
        # ⚠️ 画布归属（用户 2026-10-23：视频日志没有任何输出）
        canvas_id: str = "",
    ) -> Task:
        paths = list(ref_image_paths or [])
        roles = list(ref_roles or [])
        while len(roles) < len(paths):
            roles.append("参考图")
        task = Task(
            id=uuid.uuid4().hex[:8],
            prompt=prompt,
            canvas_id=canvas_id or "",
            duration=duration,
            ratio=ratio,
            model=model,
            mode=mode,
            auto_confirm=auto_confirm,
            auto_declare=auto_declare,
            retry_count=retry_count,
            ref_image_paths=paths,
            ref_roles=roles[:len(paths)],
            import_video_path=import_video_path,
            extra=dict(extra or {}),
        )
        ref_desc = f"｜参考图 {len(paths)} 张" if paths else ""
        extra_desc = "".join(f"｜{k} {v}" for k, v in (extra or {}).items()
                             if v not in ("", None))
        self.tasks[task.id] = task
        log_hub.step(
            f"任务 {task.id} 已创建：{prompt[:40]}{'…' if len(prompt) > 40 else ''} "
            f"｜时长 {duration}s ｜比例 {ratio} ｜模式 {mode}{ref_desc}{extra_desc}",
            task_id=task.id,
        )
        await self._queue.put(task)
        if not self._worker_started:
            self._worker_started = True
            # 支持多个视频同时生成：启动多个 worker，每个任务会占用不同豆包账号。
            # 账号数量少时任务会排队，账号多时能并行跑。
            worker_count = min(6, max(1, len(self.pool.accounts) or 1))
            for _ in range(worker_count):
                asyncio.create_task(self._worker())
        return task

    def get(self, task_id: str) -> Optional[Task]:
        return self.tasks.get(task_id)

    def cancel(self, task_id: str) -> bool:
        """取消一个任务（用户点「视频日志」里的「取消生成」时调用）。

        ⚠️ 语义要说清楚：豆包侧**已经开始的那次生成不会退额度**，
        但这里能保证：我们这边立刻停止轮询、不再等待、节点回到编辑态。
        """
        t = self.tasks.get(task_id)
        if t is None:
            return False
        if t.status in ("done", "failed", "cancelled"):
            return True
        t.cancelled = True
        t.status = "cancelled"
        t.error = None
        t.message = "已取消生成"
        try:
            self._busy.discard(t.account_id)
        except Exception:  # noqa: BLE001
            pass
        log_hub.warn(f"任务 {task_id} 已被用户取消生成", task_id=task_id)
        return True

    # -- 队列 worker ---------------------------------------------------------

    async def _worker(self) -> None:
        while True:
            task = await self._queue.get()
            try:
                await self._run_task(task)
            except Exception as exc:
                self._fail(task, f"流水线异常: {exc}")
            finally:
                if task.account_id:
                    self._busy.discard(task.account_id)
                self._queue.task_done()

    # -- 单任务流水线 ---------------------------------------------------------

    async def _run_task(self, task: Task) -> None:
        t0 = time.time()
        # 「豆包真正开始生成」的时刻（用于测量真实生成时长、调进度条预估）。
        # 默认 = 提交时刻；如果豆包要求确认，会在解钉时（用户确认后）重置。
        task._gen_started_at = t0
        task.status = "running"
        task.message = "排队中，等待可用账号…"
        _vlog(f"开始生成视频（任务 {task.id}）", task_id=task.id)

        # 1. 选账号
        acc = None
        waited = 0.0
        while acc is None:
            acc = self.pool.pick_account(exclude_busy=self._busy)
            if acc is not None:
                break

            # ⚠️⚠️ **所有账号都被风控隔离 → 立刻失败，别排队空等**
            #   （用户 2026-10-23：「确认豆包所有账号处于风控隔离直接提示，
            #     不要继续生成等待了」）。
            #   隔离期长达数小时，等下去毫无意义 —— 用户只会看到
            #   「排队中，等待可用账号…」一直转，却永远等不到。
            all_q, recover_in = self.pool.all_quarantined()
            if all_q:
                mins = max(1, int(round(recover_in / 60.0)))
                msg = (
                    f"所有豆包账号都处于风控隔离中（最早约 {mins} 分钟后自动恢复），"
                    f"已停止本次生成以免长时间空等。"
                    f"建议：① 到「账号池」再登录一个豆包账号（可并行生成）；② 稍后重试。"
                )
                log_hub.warn(f"任务 {task.id} {msg}", task_id=task.id)
                self._fail(task, msg)
                return
            wait, kind = self.pool.describe_wait(self._busy)
            task.message = _wait_message(kind, wait)
            if waited <= 1:
                log_hub.warn(
                    f"任务 {task.id} 暂无可用账号（{kind}）：{task.message}",
                    task_id=task.id,
                )
            else:
                log_hub.log(
                    f"任务 {task.id} 仍在等待账号（已等 {int(waited // 60)} 分）：{task.message}",
                    task_id=task.id, level="info",
                )
            # ⚠️⚠️ 必须有上限（用户 2026-10-21「视频一直卡着」）：
            #   账号被隔离 2 小时 + 唯一可用账号被别的任务占着时，这个 while
            #   原来会**无限**转下去 —— 节点上「已等待 X 分」一直涨，永远不出结果、
            #   也不报错，用户只能以为功能坏了。
            #   现在等满 MAX_ACCOUNT_WAIT 就失败，并给出**可操作**的建议。
            if waited >= MAX_ACCOUNT_WAIT:
                self._fail(
                    task,
                    f"等待可用豆包账号超过 {int(MAX_ACCOUNT_WAIT // 60)} 分钟仍未开始生成"
                    f"（{kind}）。建议：① 在「账号池」里再登录一个豆包账号（可并行生成）；"
                    f"② 稍后重试。",
                )
                return
            sleep_for = min(30.0, max(5.0, wait if wait > 0 else 5.0))
            await asyncio.sleep(sleep_for)
            waited += sleep_for
        self._busy.add(acc.id)
        task.account_id = acc.id
        delay = self.pool.recommended_delay(acc.id)
        if delay > 0:
            log_hub.log(
                f"账号 {acc.id} 距上次使用太近，节流等待 {int(delay)} 秒（防风控）",
                task_id=task.id, account_id=acc.id, level="info",
            )
            await asyncio.sleep(delay)
        log_hub.step(
            f"任务 {task.id} 调度到账号 {acc.id}（{acc.nickname}，今日余量 {acc.quota_remaining()} 点）",
            task_id=task.id, account_id=acc.id,
        )

        # 2. 建客户端
        try:
            client = await self._get_client(acc.id)
        except Exception as exc:
            self.pool.report_failure(acc.id, f"会话加载失败: {exc}")
            self._fail(task, f"账号 {acc.id} 会话加载失败（可能已过期，请删除后重新扫码登录）: {exc}", acc.id)
            return

        # 3. 生成（先做网络预检，网络故障自动重试）
        try:
            async with client:
                await self._preflight(client, task, acc.id)
                result = await self._generate(client, task, acc.id)
        except DoubaoChatError as exc:
            msg = str(exc)
            # ⚠️⚠️ 用户 2026-10-21：豆包因**版权 / 人脸**拦截时，
            #   video_v2 会在异常上挂 blocked_kind（外部包，不能改它的类，
            #   但没 __slots__ → 动态属性可行）。
            #   这里落到 task 上 → 前端据此在视频节点里复刻豆包那张「生成失败」卡片。
            _blocked = str(getattr(exc, "blocked_kind", "") or "")
            if _blocked:
                task.blocked_kind = _blocked
                log_hub.warn(
                    f"豆包拦截类别：{_blocked}（前端将显示生成失败卡片）",
                    task_id=task.id, account_id=acc.id,
                )
            # ⚠️ **限流要排在风控前面判断**（2026-10-16 补）：这个分支原来完全没有限流识别，
            # 撞了 429 就直接 `_fail` 结束任务 —— 不换账号、不记冷却，
            # 表现就是「一直撞同一堵墙」。
            # 现在：冷却当前账号 → 记失败 → **换一个账号重跑**，
            # 全账号都在冷却时把任务放回队列（下一步 while 会等 next_wait_seconds）。
            # ⚠️ 顺序有讲究：先额度、再限流、最后风控。
            #   · 额度用尽的文案里常带「上限/次数」，若先判限流会被误归类；
            #   · 风控（验证码）是**封号级**，判断放在后面，
            #     避免把「额度用尽」误判成风控 → 直接隔离账号。
            if _is_quota_exhausted(msg):
                # 额度耗尽不该只是 report_failure（那是短暂冷却），
                # 要把账号标记为当天不可用，否则 pick_account 会反复选它。
                self.pool.mark_quota_exhausted(acc.id)
                log_hub.warn(
                    f"账号 {acc.id} 今日额度/次数已用尽，换下一个账号重试",
                    task_id=task.id, account_id=acc.id,
                )
                self._busy.discard(acc.id)
                self._requeue(task, "该账号今日生成次数已达上限，正在换一个账号重试")
                return
            if _is_rate_limited(msg):
                # ⚠️⚠️ **不能 report_failure**（2026-10-21 用户：「账号1 能正常生成，
                #   为什么提示风控了？」）：豆包对自动化请求统一回
                #   `710022002 block / 当前服务访问频繁`，真实原因常常是**额度耗尽**；
                #   旧逻辑连续 3 次就把账号隔离 2 小时 → UI 显示成「风控」。
                #   ✅ 只做 15 分钟短期冷却，不计失败、不隔离。
                self.pool.report_soft_cooldown(
                    acc.id, 15, "豆包拒绝：当前服务访问频繁（常见于额度用尽/频率限制）")
                log_hub.warn(
                    f"账号 {acc.id} 被豆包拒绝（访问频繁/额度），短期冷却 15 分钟并换号，"
                    f"不计入风控",
                    task_id=task.id, account_id=acc.id,
                )
                self._busy.discard(acc.id)
                # 重新排队而不是直接失败：限流是暂时的，等下一个账号。
                # ⚠️ 文案用豆包的原话「当前服务访问频繁」——用户要看到的就是这句，
                #   换成「被限流」这种术语用户看不懂是什么情况。
                self._requeue(task, "当前服务访问频繁，正在换一个账号重试")
                return
            if any(k.lower() in msg.lower() for k in _RISK_KEYWORDS):
                self.pool.report_captcha(acc.id)
                self._fail(task, f"触发豆包风控，账号 {acc.id} 已自动隔离冷却，任务失败: {msg}", acc.id)
            elif (
                "豆包审核未通过" in msg
                and task.auto_declare
                and task.retry_count < 2
            ):
                # 内容审核拒绝：自动声明/重试最多 2 次（第一次声明，第二次再试）
                statement = (
                    FACE_STATEMENT
                    if any(k in msg for k in ("真人", "人脸", "肖像"))
                    else AUTHORIZATION_STATEMENT
                )
                new_prompt = task.prompt
                if not any(s in new_prompt for s in (AUTHORIZATION_STATEMENT, FACE_STATEMENT)):
                    new_prompt = f"{task.prompt}\n{statement}"
                new_retry_count = task.retry_count + 1
                label = "已自动声明并重新排队" if new_retry_count == 1 else "已再次自动重试"
                log_hub.warn(
                    f"{label}（第 {new_retry_count} 次）",
                    task_id=task.id, account_id=acc.id,
                )
                new_task = await self.submit(
                    prompt=new_prompt,
                    duration=task.duration,
                    ratio=task.ratio,
                    model=task.model,
                    mode=task.mode,
                    auto_confirm=task.auto_confirm,
                    auto_declare=task.auto_declare,
                    ref_image_paths=task.ref_image_paths,
                    ref_roles=task.ref_roles,
                    import_video_path=task.import_video_path,
                    retry_count=new_retry_count,
                )
                self._fail(
                    task,
                    f"豆包审核未通过，{label}（新任务 {new_task.id} 已加入队列）: {msg}",
                    acc.id,
                )
            else:
                self.pool.report_failure(acc.id, msg[:120])
                self._fail(task, f"生成失败（账号 {acc.id}）: {msg}", acc.id)
            emit_diagnosis(log_hub, diagnose_exception(msg, task), task_id=task.id, account_id=acc.id)
            return
        except Exception as exc:
            msg = str(exc)
            network = is_network_error(msg)
            # ⚠️⚠️ **普通异常也要判额度/限流**（用户 2026-10-18 报「生成异常: 'str'
            #   object has no attribute 'get'」）。
            #   根因：豆包限流时返回的是**纯文本**而不是 JSON，解析后拿到 str，
            #   后面 `home.get("data")` 就抛 AttributeError —— **真正的「访问频繁」被
            #   类型错误掩盖了**，于是既没换号、也没提示上限。
            #   ✅ 现在：先按「原始异常文本」判额度/限流 → 走与 DoubaoChatError
            #      一样的换号逻辑；判不出来再落到通用兜底。
            if _is_quota_exhausted(msg):
                self.pool.mark_quota_exhausted(acc.id)
                log_hub.warn(
                    f"账号 {acc.id} 今日额度/次数已用尽，换下一个账号重试",
                    task_id=task.id, account_id=acc.id,
                )
                self._busy.discard(acc.id)
                self._requeue(task, "该账号今日生成次数已达上限，正在换一个账号重试")
                return
            if _is_rate_limited(msg):
                # 同上：只短冷却，不计失败、不隔离（见上一个分支的说明）
                self.pool.report_soft_cooldown(
                    acc.id, 15, "豆包拒绝：当前服务访问频繁（常见于额度用尽/频率限制）")
                log_hub.warn(
                    f"账号 {acc.id} 被豆包拒绝（访问频繁/额度），短期冷却 15 分钟并换号，"
                    f"不计入风控",
                    task_id=task.id, account_id=acc.id,
                )
                self._busy.discard(acc.id)
                # ⚠️ 用豆包原话「当前服务访问频繁」（用户 2026-10-18 明确要求）
                self._requeue(task, "当前服务访问频繁，正在换一个账号重试")
                return
            if network:
                log_hub.warn(
                    f"本次为网络/DNS 故障，不累计账号 {acc.id} 的失败次数",
                    task_id=task.id, account_id=acc.id,
                )
            elif _is_internal_error(msg):
                # ⚠️⚠️ **不要把这个错误算到账号头上**（用户 2026-10-21）：
                #   `'str' object has no attribute 'get'` 是豆包回纯文本时我们的解析炸了，
                #   旧逻辑走 report_failure → 连续 3 次 → 账号被隔离 2 小时。
                #   结果是「一个代码 bug 直接废掉一个账号」，两个视频只剩一个 worker 能跑。
                #   ✅ 内部错误：不累计失败次数、不隔离；换账号重试（换个账号可能绕开），
                #      超过次数就失败并把原始异常摆到用户面前，方便定位。
                log_hub.error(
                    f"内部错误（不计入账号 {acc.id} 的失败次数）: {msg}",
                    task_id=task.id, account_id=acc.id,
                )
                self._busy.discard(acc.id)
                self._requeue(task, f"内部解析错误，正在换个账号重试（{msg[:60]}）")
                emit_diagnosis(log_hub, diagnose_exception(msg, task), task_id=task.id, account_id=acc.id)
                return
            else:
                self.pool.report_failure(acc.id, msg[:120])
            # ⚠️ 提示里带上「可能是额度/限流」的引导：豆包把「访问频繁」「次数用完」
            #   这类信息散落在不同文案里，用户看到一个技术错误根本不知道该干嘛。
            hint = ""
            if any(k in msg for k in ("访问频繁", "操作频繁", "频繁", "上限", "额度", "次数")):
                hint = "（可能是豆包访问频繁或今日次数已达上限，建议稍后重试或换账号）"
            self._fail(task, f"生成异常（账号 {acc.id}）: {msg}{hint}", acc.id)
            emit_diagnosis(log_hub, diagnose_exception(msg, task), task_id=task.id, account_id=acc.id)
            return

        if not result.videos:
            self.pool.report_failure(acc.id, "响应中无视频")
            self._fail(
                task,
                "豆包返回成功但没有视频数据：通常是内容审核/模型拒绝，具体排查见实时日志的 [诊断] 条目",
                acc.id,
            )
            emit_diagnosis(log_hub, diagnose_no_video(task), task_id=task.id, account_id=acc.id)
            return

        video = result.videos[0]
        task.video_url = video.video_url
        task.duration_actual = video.duration or 0.0
        task.cover_url = video.cover_url or ""
        log_hub.ok(
            f"任务 {task.id} 生成完成：实际时长 {task.duration_actual:.0f}s，"
            f"开始去水印处理与下载",
            task_id=task.id, account_id=acc.id,
        )

        # 4. 去水印兜底 + 下载（网络错误自动重试）
        save_name = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{task.id}_{acc.id}.mp4"
        dest = OUTPUT_DIR / save_name
        vid = getattr(result, "_vids", [""])[0] if getattr(result, "_vids", None) else ""

        def ntrace(level: str, text: str) -> None:
            log_hub.log(text, level=level, task_id=task.id, account_id=acc.id)

        clean_url = getattr(result, "_clean_url", "") or ""
        final_url = ""
        if clean_url:
            log_hub.ok("已换取无水印原始流地址（aispace），开始下载", task_id=task.id)
            final_url = clean_url
        else:
            # aispace 无水印链路失败时：再尝试 media get_play_info。
            # 不保存带水印视频到节点；确实取不到无水印地址则任务失败提示。
            if vid:
                try:
                    fallback_clean = await fetch_original_url_by_vid(vid)
                    if fallback_clean:
                        log_hub.ok("aispace 无水印地址未取到，已通过 media get_play_info 换取无水印地址", task_id=task.id)
                        final_url = fallback_clean
                except Exception as exc:
                    log_hub.warn(f"media get_play_info 无水印兜底失败（{str(exc)[:150]}）", task_id=task.id)
        if not final_url:
            self._fail(
                task,
                "未获取到无水印视频地址，未放入生成结果（已尝试 aispace 无水印链路）",
                acc.id,
            )
            return

        try:
            size = await run_with_retry(
                lambda: download_video(final_url, dest),
                trace=ntrace, label="视频下载",
            )
        except Exception as exc:
            self._fail(task, f"无水印视频下载失败: {exc}", acc.id)
            return

        task.video_file = save_name
        task.status = "done"
        task.finished_at = datetime.now().strftime("%H:%M:%S")
        _vlog(f"视频生成完成：{save_name}（{size / 1048576:.1f} MB）", task_id=task.id, level="ok")
        task.message = f"完成，已保存 {save_name}（{size / 1048576:.1f} MB）"
        # 豆包账号每日额度按“生成次数”计：无论 5 秒还是 10 秒，每次消耗 1 次
        self.pool.report_success(acc.id, cost=1)
        # ⚠️ 两个耗时都要记（用户 2026-10-24 要我按真实时长校准进度条）：
        #   · 生成耗时 = 豆包真的开跑 → 拿到视频（**这是进度条该模拟的时长**）
        #   · 总耗时   = 任务创建 → 拿到视频（含排队、等确认）
        _gen_sec = time.time() - getattr(task, "_gen_started_at", t0)
        log_hub.ok(
            f"任务 {task.id} 完成 ✅ 保存至 output/{save_name}"
            f"（{size / 1048576:.1f} MB，生成耗时 {_gen_sec:.0f} 秒 / "
            f"总耗时 {time.time() - t0:.0f} 秒）",
            task_id=task.id, account_id=acc.id,
        )

    # -- 生成与心跳 -----------------------------------------------------------

    async def _generate(self, client: DoubaoChatClient, task: Task, account_id: str) -> VideoGenerationResult:
        ref_paths = list(task.ref_image_paths or [])
        ref_roles = list(task.ref_roles or [])
        while len(ref_roles) < len(ref_paths):
            ref_roles.append("参考图")
        # 1. 逐张上传参考图（顺序 = 用户选择顺序，最多 9 张）
        ref_attachments: List[dict] = []
        for i, fp in enumerate(ref_paths):
            role = ref_roles[i] if i < len(ref_roles) else "参考图"
            log_hub.step(
                f"上传参考图 {i + 1}/{len(ref_paths)}（{role}）：{fp.name} …",
                task_id=task.id, account_id=account_id,
            )
            try:
                att = await _upload_image_retry(client, fp.read_bytes(), fp.name, task.id, account_id)
            except Exception as exc:
                log_hub.warn(
                    f"参考图 {i + 1} 上传失败（跳过）：{exc}",
                    task_id=task.id, account_id=account_id,
                )
                continue
            uri = att.get("uri", "")
            if uri:
                ref_attachments.append({
                    "type": "image",
                    "key": uri,
                    "name": fp.name,
                    "cdn_url": att.get("cdn_url", ""),
                    "width": att.get("width"),
                    "height": att.get("height"),
                    "format": att.get("format", ""),
                })
                log_hub.ok(
                    f"参考图 {i + 1}/{len(ref_paths)} 上传成功（uri={uri[:40]}…）",
                    task_id=task.id, account_id=account_id,
                )
            else:
                log_hub.warn(
                    f"参考图 {i + 1} 上传未返回 uri（跳过）",
                    task_id=task.id, account_id=account_id,
                )

        # 2. 导入视频 → 抽帧 → 逐帧上传（功能二的兜底路径）
        frame_attachments: List[dict] = []
        if task.import_video_path is not None:
            frames = await extract_video_frames(task.import_video_path, task.id)
            for i, fp in enumerate(frames):
                try:
                    att = await _upload_image_retry(client, fp.read_bytes(), fp.name, task.id, account_id)
                    if att.get("uri"):
                        frame_attachments.append({"type": "image", "key": att["uri"], "name": fp.name})
                        log_hub.ok(
                            f"导入视频抽帧 {i + 1}/{len(frames)} 上传成功",
                            task_id=task.id, account_id=account_id,
                        )
                except Exception as exc:
                    log_hub.warn(
                        f"导入视频抽帧 {i + 1} 上传失败: {exc}",
                        task_id=task.id, account_id=account_id,
                    )

        # 3. 合计最多 9 张附件；超出时优先丢弃多余的抽帧（参考图优先保留）
        room = max(0, MAX_IMAGE_ATTACHMENTS - len(ref_attachments))
        if len(frame_attachments) > room:
            log_hub.warn(
                f"附件总数超过 {MAX_IMAGE_ATTACHMENTS} 张上限，"
                f"只保留前 {room} 张视频抽帧",
                task_id=task.id, account_id=account_id,
            )
            frame_attachments = frame_attachments[:room]
        attachments = ref_attachments + frame_attachments

        if not ref_attachments and not frame_attachments:
            log_hub.warn(
                "没有可用的参考图附件，将按纯文生视频继续",
                task_id=task.id, account_id=account_id,
            )

        # 4. 组装发送给豆包的提示词：保留 @图片N 原样，让新版协议能绑定附件
        prompt = task.prompt
        role_lines: List[str] = []
        for i, role in enumerate(ref_roles[:len(ref_attachments)]):
            if role and role != "参考图":
                role_lines.append(f"第{i + 1}张参考图作为{role}参考")
        for i in range(len(frame_attachments)):
            idx = len(ref_attachments) + i + 1
            role_lines.append(f"第{idx}张参考图（来自导入视频抽帧）作为场景参考")
        if role_lines:
            prompt = f"{prompt}\n（参考图说明：{'；'.join(role_lines)}。）"

        # ── 把**真正发给豆包的东西**原样打进实时日志（用户 2026-10-21
        #    「实时日志根本没有返回豆包发送的参数」）──────────────���─────────
        # ⚠️ 以前这里只有一行「提交 seedance_v2.0 生成请求（参考图 0 张，时长 5s…）」：
        #    模型、时长、清晰度有，但**提示词正文、比例、参考图角色全都不打**。
        #    于是出问题（生成失败 / 效果不对 / 内容审核）时，用户根本没法核对
        #    「我填的和我发出去的是不是同一份」——只能猜。
        # ✅ 现在分三行打全：串参数 → 提示词全文（折叠换行）→ 参考图清单。
        log_hub.step(
            f"发送给豆包｜模型 {task.model}｜时长 {task.duration}s｜比例 {task.ratio}"
            f"｜{_extra_desc(task.extra) or ''}等待豆包生成，最长 {int(VIDEO_TIMEOUT)} 秒…",
            task_id=task.id, account_id=account_id,
        )
        log_hub.log(
            f"提示词（{len(prompt)} 字）：{_one_line(prompt)}",
            level="info", task_id=task.id, account_id=account_id,
        )
        if ref_attachments or frame_attachments:
            _refs = [
                f"{i + 1}.{a.get('name', '')}"
                + (f"（{ref_roles[i]}）" if i < len(ref_roles) and ref_roles[i] != "参考图" else "")
                for i, a in enumerate(ref_attachments)
            ]
            _refs += [f"{len(ref_attachments) + i + 1}.{a.get('name', '')}（视频抽帧）"
                      for i, a in enumerate(frame_attachments)]
            log_hub.log(
                f"参考图 {len(attachments)} 张：{'｜'.join(_refs)}",
                level="info", task_id=task.id, account_id=account_id,
            )
        else:
            log_hub.log("参考图：无（纯文生视频）", level="info",
                        task_id=task.id, account_id=account_id)
        gen_task = asyncio.create_task(
            generate_video_ex(
                client,
                prompt=prompt,
                duration=task.duration,
                ratio=task.ratio,
                model=task.model,
                attachments=attachments,
                timeout=VIDEO_TIMEOUT,
                trace_id=task.id,
                auto_confirm=task.auto_confirm,
                auto_declare=task.auto_declare,
                browser_profile_dir=str(account_dir(account_id) / "browser"),
                extra=task.extra,
                # 把豆包会话 id 记到 task 上：等确认时前端要靠它
                # 「重新打开网页让用户回复确认」（自动弹窗不保证成功）
                on_conversation_id=lambda cid: setattr(task, "conversation_id", cid),
                # ⚠️ 用户已在豆包网页回复「开始生成」→ 解掉「等你确认」提示：
                #   清 _pinned_msg 让心跳恢复刷「已等待 N 秒」，
                #   前端收到不再含「等你确认」的 message → 进度条解冻、继续加载。
                on_confirmed=lambda: _unpin_confirm_msg(task),
                # ⚠️ 用户 2026-10-21：豆包发来「视频生成参数确认」清单
                #   → 存进 task.confirm_text + 打进「视频日志」分类。
                on_confirm_request=lambda text: _on_confirm_request(task, text),
                trace_log=lambda level, text: _trace_and_pin(task, level, text,
                                                                 account_id),
            )
        )
        heartbeat = asyncio.create_task(
            self._heartbeat(task, account_id, gen_task)
        )
        try:
            result = await gen_task
        except asyncio.CancelledError:
            # ⚠️⚠️ 用户点了「取消生成」→ 心跳里 `gen_task.cancel()` 打断这里。
            #   如果不接住，CancelledError 会一路冒到 `_worker`，
            #   而 `except Exception` 接不住 BaseException → **worker 协程直接死掉**
            #   → 之后所有任务都排在队列里没人处理（`_worker_started` 已是 True，
            #   不会再补一个 worker），表现为「取消一次之后，再也生成不了」。
            if getattr(task, "cancelled", False):
                task.status = "cancelled"
                # ⚠️ 用**具体原因**（用户 2026-10-24）：自动取消时要说清「等确认超时」，
                #   笼统的「已取消生成」会让人以为是自己点的。
                task.message = getattr(task, "_cancel_reason", "") or "已取消生成"
                _vlog(task.message, task_id=task.id, level="warn")
                log_hub.warn(
                    f"任务 {task.id} 已取消：停止轮询豆包（豆包侧已开始的生成不退额度）",
                    task_id=task.id, account_id=account_id,
                )
                return
            raise
        finally:
            heartbeat.cancel()
            try:
                await heartbeat
            except asyncio.CancelledError:
                pass
        return result

    async def _heartbeat(self, task: Task, account_id: str, gen_task: asyncio.Task) -> None:
        """生成期间每 10s 更新一次文案，让用户知道"还在跑、没卡死"。

        ⚠️ 文案要**分段递进**，不能一直重复同一句 —— 用户看到静止的文字会以为卡死
        （原先一直是「已等待 N 秒（高峰期最长可能等 5-10 分钟）」，实测等 240s+
        观感就是「点了取消也没反应」）。也不写「最长可能等 5-10 分钟」这种
        让人无从判断的话 —— 只说「已等待多久」和「还能取消」。

        ⚠️ **绝不能覆盖 `wait_confirm` 这类「卡在某个具体环节」的提示**：
        豆包要求确认时 `video_v2` 会把 `task.message` 设成「⏸ 等你确认…」，
        心跳若继续刷「已等待 N 秒」，那个关键提示 10 秒就没了 →
        用户只看到「生成中」却不知道其实在等自己确认（用户实测报过）。
        """
        start = time.time()
        await asyncio.sleep(HEARTBEAT_SEC)
        while not gen_task.done():
            # ⚠️ 用户点了「取消生成」→ 立刻打断生成协程（停止轮询豆包）
            if getattr(task, "cancelled", False):
                gen_task.cancel()
                return
            # ⚠️⚠️ **「等你确认」超时 → 自动取消并释放账号**（用户 2026-10-24：
            #   「超过一段时间没有确认生成就自动取消，不要占用」）。
            #   豆包要求确认参数时任务会一直挂着等，而它**占着一个账号槽位**
            #   → 后面提交的任务只能「排队等待可用账号」（实测被占了 8 分钟以上）。
            _pinned_at = getattr(task, "_pinned_at", None)
            if _pinned_at and (time.time() - _pinned_at) >= CONFIRM_TIMEOUT_SEC:
                _mins = int(CONFIRM_TIMEOUT_SEC // 60)
                task._cancel_reason = (
                    f"等了 {_mins} 分钟仍未确认参数，已自动取消并释放账号"
                    f"（豆包侧未开始生成）。需要生成请重新提交。"
                )
                task.cancelled = True
                log_hub.warn(f"任务 {task.id} {task._cancel_reason}",
                             task_id=task.id, account_id=account_id)
                gen_task.cancel()
                return
            # ⚠️ 以「豆包真的开始生成」为计时起点（用户 2026-10-24）：
            #   等确认的那段不该算进「生成中已等待」——
            #   实测日志里出现过「刚确认完就显示已等待 20 秒」。
            elapsed = int(time.time() - getattr(task, "_gen_started_at", start))
            # 只在没被业务逻辑设过 message 时才刷（等确认 / 排队中 等提示更该被看见）
            if not getattr(task, "_pinned_msg", False):
                task.message = _progress_text(elapsed)
            log_hub.log(
                f"任务 {task.id} 生成中…已等待 {elapsed} 秒",
                task_id=task.id, account_id=account_id, level="info",
            )
            await asyncio.sleep(HEARTBEAT_SEC)

    # -- 客户端与网络预检 -------------------------------------------------------

    async def _preflight(self, client: DoubaoChatClient, task: Task, account_id: str) -> None:
        """提交前探测 doubao.com 是否可达；网络错误自动重试 3 次。"""
        import aiohttp

        async def _check() -> None:
            async with client.session.get(
                f"{client.BASE_URL}/",
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status >= 500:
                    raise RuntimeError(f"豆包首页返回 HTTP {resp.status}")
                await resp.read()

        def trace(level: str, text: str) -> None:
            log_hub.log(text, level=level, task_id=task.id, account_id=account_id)

        await run_with_retry(_check, trace=trace, label="豆包连通性预检")
        log_hub.ok(
            "网络预检通过：doubao.com 可达，开始上传参考图与提交生成请求",
            task_id=task.id, account_id=account_id,
        )

    async def _get_client(self, account_id: str) -> DoubaoChatClient:
        from .config import session_file as sf

        path = str(sf(account_id))
        return DoubaoChatClient.from_session(session_file=path, timeout_seconds=int(VIDEO_TIMEOUT))

    # -- 结果 ------------------------------------------------------------------

    def _fail(self, task: Task, reason: str, account_id: str = "") -> None:
        task.status = "failed"
        task.error = reason
        task.message = reason
        task.finished_at = datetime.now().strftime("%H:%M:%S")
        log_hub.error(f"任务 {task.id} 失败：{reason}", task_id=task.id, account_id=account_id)
        _vlog(f"生成失败：{reason}", task_id=task.id, level="error")

    # 撞限流/风控后换一个账号重试：最多换几次，避免所有账号都限流时无限重排队
    # ⚠️⚠️ **换号重试上限**（用户 2026-10-24 报「一个视频连续给豆包发送 4 次对话」）。
    #   每换一个账号 = **把提示词再发一次** = 豆包那边多一个会话。
    #   原来是 3 → 最多提交 **4 次**（1 次原始 + 3 次换号）—— 用户就是这么看到 4 个对话的。
    #   ✅ 现在 1 → 最多 2 次。想彻底只发 1 次就设 0（但那样单账号限流时任务直接失败，
    #      用户得手动重试，体验更差，所以留 1 次自动兜底）。
    _MAX_ACCOUNT_SWITCH = 1

    def _requeue(self, task: Task, reason: str) -> None:
        """把任务放回队列，换一个账号再试（限流/风控时用）。

        ⚠️ 不能用 `self.submit(...)` 重提 —— 那会生成**新任务 id**，
        前端还盯着旧 id 等结果，永远收不到。必须**原地重排**。
        换号次数记在 `retry_count` 上，超过 `_MAX_ACCOUNT_SWITCH` 才真的失败，
        否则「所有账号都在限流」会把任务无限期排队、用户永远等不到结果。
        """
        task.account_id = ""
        task.retry_count += 1
        if task.retry_count > self._MAX_ACCOUNT_SWITCH:
            self._fail(
                task,
                f"{reason}（已依次尝试 {self._MAX_ACCOUNT_SWITCH} 个账号仍不通，"
                f"可能是豆包整体限流，请稍后再试）",
            )
            return
        task.status = "queued"
        task.message = reason
        task.error = None
        log_hub.warn(
            f"{reason}；换账号重发（第 {task.retry_count} 次）——"
            f"注意：提示词会在豆包那边多一个会话",
            task_id=task.id,
        )
        self._queue.put_nowait(task)

    def public_tasks(self, limit: int = 30) -> List[dict]:
        tasks = sorted(self.tasks.values(), key=lambda t: t.created_at, reverse=True)
        return [t.public() for t in tasks[:limit]]


# ---------------------------------------------------------------------------
# 增强版 generate_video（带时长 / 多附件 / vid 捕获）
# 复用 client 的 _security_params/_extract_async_task_id/_poll_async_video/_parse_video_sse
# ---------------------------------------------------------------------------

_MENTION_RE = re.compile(r"@(?:图|图片)(\d+)(?:\(([^)]*)\))?")


def _normalize_prompt_mentions(prompt: str) -> str:
    """把前端插入的 @图N(角色) 转成豆包能看懂的「参考图N(角色)」文本。"""
    return _MENTION_RE.sub(lambda m: f"参考图{m.group(1)}" + (f"（{m.group(2)}）" if m.group(2) else ""), prompt)


async def _upload_image_retry(client, data: bytes, name: str, task_id: str, account_id: str):
    """图片上传（网络错误自动重试 3 次）。"""

    def trace(level: str, text: str) -> None:
        log_hub.log(text, level=level, task_id=task_id, account_id=account_id)

    return await run_with_retry(
        lambda: client.upload_image(data, name),
        trace=trace,
        label=f"图片上传 {name}",
    )


async def generate_video_ex(
    client: DoubaoChatClient,
    prompt: str,
    duration: int = 0,
    ratio: Optional[str] = None,
    model: str = "seedance_v2.0",
    camera_movement: Optional[str] = None,
    attachments: Optional[List[dict]] = None,
    timeout: float = 600,
    trace_id: str = "",
    trace_log=None,
    auto_confirm: bool = True,
    auto_declare: bool = True,
    browser_profile_dir: Optional[str] = None,
    extra: Optional[dict] = None,
    # 拿到豆包会话 id 时的回调（用户 2026-10-18）：
    # 等确认时要靠它让用户「重新打开网页回复确认」——自动弹窗不保证成功。
    on_conversation_id=None,
    # 豆包开始生成（用户已确认）时回调 → 解掉「等你确认」提示
    on_confirmed=None,
    # 豆包发来参数确认清单时回调（用户 2026-10-21）
    on_confirm_request=None,
) -> VideoGenerationResult:
    """视频生成入口：新版 /chat/completion 协议优先，旧版兜底。

    新版协议（2026-07 抓包）：POST /chat/completion + chat_ability(ability_type=17)
    → SSE_ACK 拿 conversation_id → 轮询 /im/chain/single 取 creation_block 视频。
    旧版 /samantha 协议仅在「新版提交阶段失败」时回退。

    `extra`：节点参数胶囊里的其余参数（清晰度/音频/数量…），**原样**透传给豆包。
    """
    try:
        return await _generate_v2(
            client, prompt, duration, ratio or "16:9", model,
            attachments, timeout, trace_id, trace_log,
            auto_confirm, auto_declare, browser_profile_dir,
            extra=extra,
            on_conversation_id=on_conversation_id,
            on_confirmed=on_confirmed,
            on_confirm_request=on_confirm_request,
        )
    except V2SubmitError as exc:
        # ⚠️⚠️ **只有「确定没送达」才回退旧版协议**（用户 2026-10-23 报
        #   「豆包生成视频重复给两个对话框发送了两段提示词」）：
        #   新版协议 POST 已 200、提示词已经进豆包，只是没解析到 conversation_id
        #   （或豆包回了 STREAM_ERROR / 限流）。这种情况下再回退旧版 `/samantha`
        #   → **又开一个新会话、把提示词再发一遍** —— 用户就在豆包里看到
        #   两个对话框各收到一段（旧版还会补自己的声明，所以两段还不一样）。
        #   ✅ delivered=True → 直接抛出去：上层 runner 会按限流/失败处理
        #      （限流会自动换账号），**不会重复发给豆包**。
        if getattr(exc, "delivered", False):
            if trace_log:
                trace_log(
                    "warn",
                    f"新版协议已把提示词送达豆包（{exc}），**不再回退旧版重发**，"
                    f"避免豆包出现两个会话",
                )
            raise
        if trace_log:
            trace_log("warn", f"新版协议提交失败（{exc}），回退旧版 /samantha 协议重试")
        return await _generate_v1(
            client, prompt, duration, ratio, camera_movement,
            attachments, timeout, trace_id, trace_log,
            auto_confirm=auto_confirm, auto_declare=auto_declare,
            browser_profile_dir=browser_profile_dir,
            on_conversation_id=on_conversation_id,
        )


async def _generate_v2(
    client: DoubaoChatClient,
    prompt: str,
    duration: int,
    ratio: str,
    model: str,
    attachments: Optional[List[dict]],
    timeout: float,
    trace_id: str,
    trace_log,
    auto_confirm: bool = True,
    auto_declare: bool = True,
    browser_profile_dir: Optional[str] = None,
    extra: Optional[dict] = None,
    on_conversation_id=None,
    # 豆包开始生成（用户已确认）时回调 → 用来解掉「等你确认」的提示
    on_confirmed=None,
    # 豆包发来参数确认清单时回调（用户 2026-10-21）
    on_confirm_request=None,
) -> VideoGenerationResult:
    """新版协议：/chat/completion → SSE_ACK → /im/chain/single。"""
    images = [
        {
            "uri": a["key"],
            "name": a.get("name", "image.png"),
            "cdn_url": a.get("cdn_url", ""),
            "width": a.get("width"),
            "height": a.get("height"),
        }
        for a in (attachments or [])
        if a.get("key")
    ]
    await refresh_doubao_version(client, trace_log)
    conversation_id, raw_submit = await submit_v2(
        client,
        prompt=prompt,
        ratio=ratio,
        duration=duration,
        model=model,
        images=images,
        trace_log=trace_log,
        extra=extra,
    )
    # 拿到会话 id 立刻回调（用户 2026-10-18）：等确认时要靠它让用户
    # 「重新打开豆包网页回复确认」—— 自动弹窗在后台/无桌面时可能起不来。
    if on_conversation_id and conversation_id:
        try:
            on_conversation_id(conversation_id)
        except Exception:
            pass
    if trace_log:
        _trace_sse(raw_submit, trace_log, "①新版提交响应")

    found = await poll_video_v2(
        client,
        conversation_id,
        timeout,
        trace_log,
        auto_confirm=auto_confirm,
        auto_declare=auto_declare,
        ratio=ratio,
        duration=duration,
        model=model,
        browser_profile_dir=browser_profile_dir,
        on_confirmed=on_confirmed,
        prompt=prompt,
        # ⚠️ 用户 2026-10-21：豆包发来参数确认清单时，把它存进任务 + 打进「视频日志」。
        on_confirm_request=on_confirm_request,
    )

    result = VideoGenerationResult(prompt=prompt)
    video = GeneratedVideo(
        video_url=found.get("video_url", ""),
        cover_url=found.get("cover_url", ""),
        duration=float(duration or 0),
    )
    result.videos.append(video)
    vid = found.get("vid", "")
    clean_url = ""
    if vid:
        try:
            clean_url = await fetch_aispace_original(client, vid, trace_log)
            if trace_log and clean_url:
                trace_log("ok", "已通过 aispace「我的创作」换取无水印原流地址")
        except Exception as exc:
            if trace_log:
                trace_log("warn", f"aispace 无水印链路失败（{exc}），稍后走兜底链路")
    try:
        result._clean_url = clean_url or ""  # type: ignore[attr-defined]
    except Exception:
        pass
    try:
        result._vids = [vid] if vid else []  # type: ignore[attr-defined]
    except Exception:
        pass
    if trace_log:
        trace_log("ok", "③卡点判定：视频已从 IM 频道取到，进入去水印与下载流程")
    return result


async def _generate_v1(
    client: DoubaoChatClient,
    prompt: str,
    duration: int,
    ratio: Optional[str],
    camera_movement: Optional[str],
    attachments: Optional[List[dict]],
    timeout: float,
    trace_id: str,
    trace_log,
    auto_confirm: bool = True,
    auto_declare: bool = True,
    browser_profile_dir=None,
    # ⚠️⚠️ 这个参数**必须在这里声明**（用户 2026-10-21 报「视频节点生成不出来」）：
    #   上面的 `generate_video` 在回退旧版协议时会把 `on_conversation_id` 传进来，
    #   函数体里也用它上报豆包会话 id —— 但签名里漏了它 →
    #   Python 直接抛 `TypeError: _generate_v1() got an unexpected keyword argument
    #   'on_conversation_id'` → **旧版协议的所有任务全部失败**。
    #   症状：任务一提交就 failed，error 是上面那句 TypeError。
    on_conversation_id=None,
) -> VideoGenerationResult:
    """旧版 /samantha/chat/completion 协议（content_type 2020/2021）。"""
    import aiohttp
    from urllib.parse import urlencode

    content_dict: Dict = {"text": prompt}
    # 时长同样要进**文本**：只放 content_dict 字段时豆包会走默认定长
    # （v2 协议实测：选 10 秒、确认提示仍说 15 秒，见 video_v2._text_message 注释）。
    if duration:
        content_dict["text"] = f"{prompt}，时长 {duration} 秒"
    if ratio:
        content_dict["ratio"] = ratio
    if camera_movement:
        content_dict["camera_movement"] = camera_movement
    if duration:
        content_dict[DURATION_FIELD] = duration

    message: Dict = {
        "content": json.dumps(content_dict, ensure_ascii=False),
        "content_type": 2020,  # SamanthaVideoGenerationInput
        "attachments": list(attachments or []),
        "references": [],
        "skill": {
            "skill_type": 17,
            "skill_type_no_default": 17,
            "skill_id": "17",
            "skill_id_no_default": "17",
        },
    }

    sent_event: Dict = {
        "messages": [message],
        "completion_option": {
            "is_regen": False,
            "with_suggest": True,
            "need_create_conversation": True,
            "launch_stage": 1,
            "is_replace": False,
            "is_delete": False,
            "is_ai_playground": False,
            "memory_type": 2,
            "message_from": 0,
            "use_deep_think": False,
            "use_auto_cot": False,
            "resend_for_regen": False,
            "enable_commerce_credit": False,
            "action_bar_skill_id": 17,
        },
        "evaluate_option": {"web_ab_params": ""},
        "local_conversation_id": str(uuid.uuid4()),
        "local_message_id": str(uuid.uuid4()),
    }

    url = f"{client.BASE_URL}/samantha/chat/completion?{urlencode(client._security_params())}"
    headers = {
        "Accept": "text/event-stream",
        "Content-Type": "application/json",
        "Agw-Js-Conv": "str",
    }

    async def _do_submit() -> str:
        """提交一次（旧版 /samantha）。

        ⚠️⚠️ **只有「连接根本没建立起来」才允许重试**（用户 2026-10-23）：
          `await resp.read()` 原来也在重试范围内 → 豆包已受理、响应流中途断开时，
          重试会把**同一条提示词再发一遍**（豆包出现两个会话）。
          ✅ 读响应失败 → 抛带 `no_retry` 的 DoubaoChatError（绝不重试）；
             只有连接阶段失败才抛原异常让它重试。
        """
        try:
            async with client.session.post(
                url,
                data=json.dumps(sent_event, ensure_ascii=False),
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=60),
            ) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    raise DoubaoChatError(
                        f"generate_video failed ({resp.status}): {error_text[:500]}")
                raw_bytes = await resp.read()
        except DoubaoChatError:
            raise
        except Exception as exc:  # noqa: BLE001
            if is_connect_stage_error(exc):
                raise            # 连接没建立 → 一定没送达 → 可安全重试
            err = DoubaoChatError(
                f"旧版提交响应中断（提示词可能已送达，未重试）："
                f"{type(exc).__name__}: {str(exc)[:200]}")
            # DoubaoChatError 来自外部包（doubao2api），不能加 __slots__ 前的属性？
            # 它是普通 Exception 子类，动态挂属性没问题。
            err.no_retry = True
            raise err from exc
        return raw_bytes.decode("utf-8", errors="replace")

    raw = await run_with_retry(
        _do_submit, trace=trace_log,
        label="旧版协议提交 /samantha/chat/completion",
        # 提交是非幂等的：只在连接阶段失败时重试
        retry_if=is_connect_stage_error,
    )

    if trace_log:
        _trace_sse(raw, trace_log, "①提交响应")

    # ⚠️⚠️ **纯文本限流检测**（用户 2026-10-21 报「视频节点生成不出来」）：
    #   豆包限流时返回的是**纯文本**「当前服务访问频繁，请稍后重试」，
    #   不是 JSON。之前这里直接往下走 → `_trace_sse` 里 `data.get()` 抛
    #   `'str' object has no attribute 'get'` → **真因被类型错误掩盖**，
    #   既不换号也不提示限流 → 用户只看到一句天书。
    # ✅ 先把纯文本错误捞出来：命中限流关键词就抛 DoubaoChatError（带原文），
    #   上层 runner 会识别 → 换账号重试 / 给用户明确提示。
    plain = _extract_plain_text_error(raw)
    if plain:
        joined = " ".join(plain)[:300]
        if trace_log:
            trace_log("warn", f"①纯文本响应：{joined}")
        if any(k in joined for k in ("访问频繁", "操作频繁", "服务过载", "繁忙", "请稍后重试", "稍后重试")):
            raise DoubaoChatError(f"generate_video: {joined}")

    task_id = client._extract_async_task_id(raw)
    if not task_id:
        # 没有异步任务ID：豆包可能在提交阶段就直接拒绝/返回同步结果
        texts = _extract_video_sse_texts(raw)
        if texts and trace_log:
            trace_log("warn", f"②卡点：豆包未受理异步生成，直接返回文本：{texts[:3]}")
        if any("服务过载" in t or "重试" in t for t in texts):
            raise DoubaoChatError("generate_video: 服务过载，请稍后重试")

        # 豆包新版已受理时，会在旧协议里直接返回文字“这就为您生成视频…”，
        # 但没有 async_task_id。此时应继续通过 IM 频道等待/回收视频，而不是判失败。
        accepted = any(
            ("这就为您生成视频" in t)
            or ("本次使用" in t and "预计等待" in t)
            or ("预计等待" in t and "消耗每日免费额度" in t)
            for t in texts
        )
        if accepted:
            if trace_log:
                trace_log("ok", "豆包已受理生成（文本确认），改用 IM 频道继续等待视频")
            conv_id = await _find_latest_conversation(client)
            if not conv_id:
                # 极少数情况下刚建会话可能还没进 recent_conv，先尝试本地会话号
                conv_id = _extract_local_conversation_id(raw)
            # ⚠️⚠️ **旧版路径也必须上报 conversation_id**（用户 2026-10-18 报障）：
            #   新版路径在 `_generate_v2` 里上报了，旧版这条**漏了** →
            #   走旧版回退的任务，`task.conversation_id` 永远是空 →
            #   点「打开豆包网页端」只会报「豆包会话尚未建立，请稍后再点（生成仍在继续）」，
            #   而**视频其实正在正常生成**（用户截图里就是这个状态）。
            # ✅ 这里补上报，按钮就能用了。
            if conv_id and on_conversation_id:
                try:
                    on_conversation_id(conv_id)
                except Exception:
                    pass
            if not conv_id:
                _save_sse_dump(raw, trace_id, trace_log)
                raise DoubaoChatError(
                    "豆包已受理但无法定位会话 ID，无法接管等待视频；"
                    "请到豆包网页手动查看该视频"
                )
            found = await poll_video_v2(
                client, conv_id, timeout, trace_log,
                auto_confirm=auto_confirm, auto_declare=auto_declare,
                ratio=ratio or "16:9", duration=duration or 5,
                model="seedance_v2.0", browser_profile_dir=browser_profile_dir,
            )
            result = VideoGenerationResult(prompt=prompt)
            video = GeneratedVideo(
                video_url=found.get("video_url", ""),
                cover_url=found.get("cover_url", ""),
                duration=float(duration or 0),
            )
            result.videos.append(video)
            vid = found.get("vid", "")
            clean_url = ""
            if vid:
                try:
                    clean_url = await fetch_aispace_original(client, vid, trace_log)
                    if trace_log and clean_url:
                        trace_log("ok", "已通过 aispace「我的创作」换取无水印原流地址")
                except Exception as exc:
                    if trace_log:
                        trace_log("warn", f"aispace 无水印链路失败（{exc}），稍后走兜底链路")
            try:
                result._clean_url = clean_url or ""  # type: ignore[attr-defined]
            except Exception:
                pass
            try:
                result._vids = [vid] if vid else []  # type: ignore[attr-defined]
            except Exception:
                pass
            if trace_log:
                trace_log("ok", "③卡点判定：视频已从 IM 频道取到，进入去水印与下载流程")
            return _attach_vids(result, raw)
        try:
            result = client._parse_video_sse(raw, prompt)
        except Exception:
            _save_sse_dump(raw, trace_id, trace_log)
            raise
        if not result.videos and trace_log:
            trace_log("warn", "②卡点判定：任务没进入异步生成队列，也没有视频URL → 提交阶段就被审核/模型拒绝")
            _save_sse_dump(raw, trace_id, trace_log)
        return _attach_vids(result, raw)

    raw_poll = await _poll_async_video_raw(client, task_id, timeout, trace_log)
    if trace_log:
        _trace_sse(raw_poll, trace_log, f"②轮询响应(task={task_id})")

    try:
        result = client._parse_video_sse(raw_poll, prompt)
    except Exception:
        _save_sse_dump(raw + "\n\n===== poll =====\n\n" + raw_poll, trace_id, trace_log)
        raise

    if not result.videos and trace_log:
        trace_log("warn", "③卡点判定：轮询流已正常结束，但最后没有 content_type=2021 的视频URL → 豆包服务端完成了任务却未产出视频（审核/模型拒绝）")
        _save_sse_dump(raw + "\n\n===== poll =====\n\n" + raw_poll, trace_id, trace_log)

    return _attach_vids(result, raw + raw_poll)


def _extract_plain_text_error(raw: str) -> str:
    """从 SSE 里提取**纯文本**错误（豆包限流时不是 JSON，而是一句话）。

    ⚠️⚠️ 豆包限流的真实返回形如：
        data: 当前服务访问频繁，请稍后重试
      `json.loads()` 得到的是 **str**（不是 dict）→ 后面 `data.get(...)` 直接炸
      `AttributeError: 'str' object has no attribute 'get'`，
      **把真正的「访问频繁」掩盖成类型错误**（用户 2026-10-21 报「视频生成不出来」）。
    ✅ 这里专门把这种「整块都是纯文本」的 SSE 段落挑出来。
    """
    out: List[str] = []
    for block in (raw or "").split("\n\n"):
        if not block.strip():
            continue
        for line in block.strip().split("\n"):
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if not payload:
                continue
            try:
                parsed = json.loads(payload)
            except json.JSONDecodeError:
                parsed = None
            # 整段就是一句话 → 纯文本错误
            if isinstance(parsed, str) and parsed.strip():
                out.append(parsed.strip())
            elif parsed is None and payload:
                # 连 JSON 都不是 → 也当纯文本（但要排除明显是 JSON 片段的）
                if not payload.startswith(("{", "[")):
                    out.append(payload)
    return out


def _extract_video_sse_texts(raw: str) -> List[str]:
    """从视频 SSE 里提取 content_type=2001 的纯文本消息（通常是拒绝/过载原因）。"""
    texts: List[str] = []
    for block in (raw or "").split("\n\n"):
        if not block.strip():
            continue
        data_str = ""
        for line in block.strip().split("\n"):
            if line.startswith("data:"):
                data_str = line[5:].strip()
        if not data_str:
            continue
        try:
            data = json.loads(data_str)
            if data.get("event_type") != 2001:
                continue
            event_data_str = data.get("event_data", "")
            ed = json.loads(event_data_str) if isinstance(event_data_str, str) else (event_data_str or {})
            msg = ed.get("message", {}) if isinstance(ed, dict) else {}
            # ⚠️ 同上：message 可能是字符串 → 先判类型再 .get（不然 AttributeError）
            if not isinstance(msg, dict) or msg.get("content_type") != 2001:
                continue
            content_str = msg.get("content", "")
            content = json.loads(content_str) if isinstance(content_str, str) else content_str
            if isinstance(content, dict) and content.get("text"):
                texts.append(str(content["text"]))
        except (json.JSONDecodeError, KeyError, AttributeError):
            continue
    return texts


def _extract_local_conversation_id(raw: str) -> Optional[str]:
    """从旧版 /samantha 提交响应里尽量取出会话号（local_conversation_id 优先于 0）。"""
    for block in (raw or "").split("\n\n"):
        if not block.strip():
            continue
        data_str = ""
        for line in block.strip().split("\n"):
            if line.startswith("data:"):
                data_str = line[5:].strip()
        if not data_str:
            continue
        try:
            data = json.loads(data_str)
            if data.get("event_type") != 2002:
                continue
            event_data_str = data.get("event_data", "")
            ed = json.loads(event_data_str) if isinstance(event_data_str, str) else (event_data_str or {})
            if not isinstance(ed, dict):
                continue
            conv_id = str(ed.get("conversation_id") or "")
            local_id = str(ed.get("local_conversation_id") or "")
            if conv_id and conv_id != "0":
                return conv_id
            if local_id and local_id != "0":
                return local_id
        except (json.JSONDecodeError, KeyError, AttributeError):
            continue
    return None


async def _poll_async_video_raw(
    client: DoubaoChatClient, task_id: str, timeout: float, trace_log=None
) -> str:
    """轮询豆包异步生成任务，返回原始 SSE 文本（保留全部细节供诊断）。"""
    import aiohttp
    from urllib.parse import urlencode

    params = client._security_params()
    params.pop("fp", None)
    url = f"{client.BASE_URL}/samantha/chat/async/stream?{urlencode(params)}"
    headers = {
        "Accept": "text/event-stream",
        "Content-Type": "application/json",
        "Agw-Js-Conv": "str",
    }
    body = json.dumps({"task_id": task_id, "event_id": 0})

    async def _do_poll() -> str:
        async with client.session.post(
            url,
            data=body,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            if resp.status != 200:
                error_text = await resp.text()
                raise DoubaoChatError(
                    f"generate_video async poll failed ({resp.status}): {error_text[:500]}"
                )
            return (await resp.read()).decode("utf-8", errors="replace")

    return await run_with_retry(_do_poll, trace=trace_log, label="旧版协议轮询 async/stream")


def _trace_sse(raw: str, trace_log, title: str) -> None:
    """逐事件解读豆包 SSE，输出到实时日志（最多 25 条明细 + 1 条统计）。

    兼容两种 SSE 格式：
      1. 文本 SSE：event: SSE_ACK / data: {...}
      2. JSON SSE：data: {"event_type":2001,"event_data":"{...}"}
    """
    if not raw or trace_log is None:
        return
    counts: Dict[str, int] = {}
    lines: List[str] = []
    for block in raw.split("\n\n"):
        if not block.strip():
            continue
        event_name = ""
        data_str = ""
        for line in block.strip().split("\n"):
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_str = line[5:].strip()
        if not data_str:
            continue

        # 文本 SSE：按 event 名统计，SSE_ACK 提取会话号，其余不刷屏
        try:
            data = json.loads(data_str)
        except json.JSONDecodeError:
            if event_name:
                counts[event_name] = counts.get(event_name, 0) + 1
                if event_name == "SSE_ACK":
                    lines.append(f"{title} · event=SSE_ACK · 原始={data_str[:200]}")
                elif event_name == "STREAM_ERROR":
                    # ⚠️ 只打**报错原因**，不打原始报文/错误码
                    #   （用户 2026-10-18：「我看到的只需要返回报错原因文字」）
                    lines.append(f"{title} · event=STREAM_ERROR · {_stream_error_reason(data_str)}")
            continue

        # ⚠️⚠️ **豆包限流时返回的是纯文本而不是 JSON**（用户 2026-10-21 报
        #   「视频节点生成不出来」，实际是旧版协议回退时炸在这里）：
        #   `json.loads("当前服务访问频繁，请稍后重试")` → 得到 **str** →
        #   下一行 `data.get("event_type")` → `AttributeError:
        #   'str' object has no attribute 'get'` →
        #   **真正的「访问频繁」被类型错误掩盖**，既不换号也不提示限流。
        # ✅ 这里必须先判类型：不是 dict 就按「纯文本」处理。
        #   ⚠️ 本函数只做**日志摘要**，**不能在这里抛异常**（会打断主流程）→
        #      真正的限流判定放在调用方（见 `_generate_v1` 提交响应处）。
        if not isinstance(data, dict):
            reason = str(data)[:200]
            if event_name == "STREAM_ERROR":
                lines.append(f"{title} · event=STREAM_ERROR · {reason}")
            else:
                lines.append(f"{title} · 纯文本响应 · {reason}")
            continue

        event_type = data.get("event_type") or event_name
        counts[event_type] = counts.get(event_type, 0) + 1
        if not event_type:
            continue

        event_data_str = data.get("event_data", "")
        try:
            ed = json.loads(event_data_str) if isinstance(event_data_str, str) else (event_data_str or {})
        except json.JSONDecodeError:
            ed = {}
        # ⚠️⚠️ `event_data.message` **不一定是对象**（用户 2026-10-21 实测堆栈）：
        #   豆包限流/报错时会把它塞成一个**字符串**，
        #   例如 {"event_data": "{\"message\": \"当前服务访问频繁，请稍后重试\"}"}
        #   → `msg.get(` 直接抛 `AttributeError: 'str' object has no attribute 'get'`，
        #   把真正的「访问频繁」掩盖成类型错误（账号还被误判成连续失败而隔离）。
        #   ✅ 不是 dict 就当作纯文本摘要打出来，绝不在这里抛。
        msg = ed.get("message", {}) if isinstance(ed, dict) else {}
        if not isinstance(msg, dict):
            lines.append(f"{title} · 纯文本/消息 · {str(msg)[:200]}")
            continue
        content_type = msg.get("content_type")
        content = msg.get("content", "")
        if isinstance(content, str):
            try:
                content = json.loads(content)
            except json.JSONDecodeError:
                pass

        parts: List[str] = []
        if ed.get("is_finish"):
            parts.append("finish=1")
        fin_reason = ed.get("fin_reason") or {}
        if fin_reason:
            parts.append(f"fin_reason={fin_reason}")
        if content_type is not None:
            parts.append(f"content_type={content_type}")
        if isinstance(content, dict):
            keys = [str(k) for k in list(content.keys())[:10]]
            if keys:
                parts.append("字段=" + ",".join(keys))
            for key in ("status", "error_code", "code", "description", "message", "gen_status", "text"):
                if key in content and content[key] is not None:
                    val = str(content[key])[:120]
                    parts.append(f"{key}={val}")
            # 视频/任务结果常藏在 data[] 或 tasks{} 里，再看一层
            inner = content.get("data")
            if isinstance(inner, list) and inner and isinstance(inner[0], dict):
                for key in ("status", "error_code", "code", "description", "message", "gen_status",
                            "video_url", "url", "vid", "duration", "model", "music_gen_failed",
                            "music_gen_failed_msg"):
                    if inner[0].get(key) is not None:
                        val = str(inner[0][key])[:120]
                        parts.append(f"item.{key}={val}")
            elif isinstance(inner, dict):
                for key in ("status", "error_code", "code", "description", "message"):
                    if inner.get(key) is not None:
                        parts.append(f"data.{key}={str(inner[key])[:120]}")
            tasks = content.get("tasks")
            if isinstance(tasks, dict) and tasks:
                first = next(iter(tasks.values()), {})
                if isinstance(first, dict):
                    for key in ("status", "error_code", "gen_status", "music_gen_failed",
                                "music_gen_failed_msg", "vid", "title"):
                        if first.get(key) is not None:
                            parts.append(f"task.{key}={str(first[key])[:120]}")
        elif isinstance(content, str) and content:
            parts.append(f"内容={content[:120]}")

        if event_type == 2005:
            parts.append(f"event_data={str(event_data_str)[:200]}")
            lines.append(f"{title} · event=2005(错误) · " + " | ".join(parts))
        else:
            lines.append(f"{title} · event={event_type} · " + (" | ".join(parts) if parts else "（无明细）"))

        if len(lines) >= 25:
            break

    if counts:
        trace_log("info", f"{title} 事件统计：{counts}")
    for line in lines:
        trace_log("warn" if "event=2005" in line else "info", line)


def _save_sse_dump(raw: str, trace_id: str, trace_log=None) -> None:
    """失败时把原始 SSE 存到 logs/ 目录，便于事后精确排查。"""
    if not raw:
        return
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        name = f"video_sse_failed_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{trace_id or 'task'}.txt"
        path = LOGS_DIR / name
        path.write_text(raw[:2_000_000], encoding="utf-8")
        if trace_log:
            trace_log("warn", f"[证据留存] 原始 SSE 已保存：{path}")
    except Exception:
        pass


_VID_RE = re.compile(r'\\{0,4}"vid\\{0,4}":\\{0,4}"(\d{10,30})\\{0,4}"')


def _attach_vids(result: VideoGenerationResult, raw: str) -> VideoGenerationResult:
    vids = list(dict.fromkeys(_VID_RE.findall(raw or "")))
    try:
        result._vids = vids  # type: ignore[attr-defined]
    except Exception:
        pass
    return result


# ---------------------------------------------------------------------------
# 导入视频抽帧（功能二的兜底路径）
# ---------------------------------------------------------------------------

def _find_ffmpeg() -> tuple:
    """定位 ffmpeg / ffprobe：优先项目 tools/ 目录，其次系统 PATH。"""
    import shutil

    local = PROJECT_TOOLS / "ffmpeg.exe"
    if local.exists():
        probe = PROJECT_TOOLS / "ffprobe.exe"
        return str(local), str(probe if probe.exists() else local)
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg, shutil.which("ffprobe") or sys_ffmpeg
    return "", ""


async def extract_video_frames(
    video_path: Path, task_id: str, max_frames: int = VIDEO_EXTRACT_FRAMES
) -> List[Path]:
    """用 ffmpeg 从导入视频抽首帧与关键帧作为参考图。不可用时返回空列表。"""
    ffmpeg, ffprobe = _find_ffmpeg()
    if not ffmpeg:
        log_hub.warn(
            "未找到 ffmpeg，无法从导入视频抽帧；将仅使用参考图生成。"
            "请把 ffmpeg.exe / ffprobe.exe 放入项目 tools/ 目录，或安装后加入 PATH。",
            task_id=task_id,
        )
        return []

    out_dir = TMP_DIR / f"frames_{task_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    frames: List[Path] = []

    proc = await asyncio.create_subprocess_exec(
        ffprobe, "-v", "quiet", "-print_format", "json", "-show_format",
        str(video_path),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    duration = 0.0
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
        data = json.loads(out.decode("utf-8", errors="replace") or "{}")
        duration = float(data.get("format", {}).get("duration", 0) or 0)
    except Exception:
        pass

    stamps = [0.0]
    if duration > 4:
        stamps = [0.0, duration * 0.5, duration * 0.9][:max_frames]

    for i, ts in enumerate(stamps):
        out_file = out_dir / f"frame_{i}.jpg"
        proc = await asyncio.create_subprocess_exec(
            ffmpeg, "-y", "-ss", f"{ts:.2f}", "-i", str(video_path),
            "-frames:v", "1", "-q:v", "3", str(out_file),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            await asyncio.wait_for(proc.wait(), timeout=30)
            if out_file.exists() and out_file.stat().st_size > 0:
                frames.append(out_file)
        except asyncio.TimeoutError:
            proc.kill()

    log_hub.log(
        f"导入视频抽帧完成：{len(frames)} 帧（时长 {duration:.1f}s）",
        task_id=task_id, level="info",
    )
    return frames
