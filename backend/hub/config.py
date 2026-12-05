# -*- coding: utf-8 -*-
"""全局配置：目录布局、生成参数与风控默认参数。"""
from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# 目录布局
# ---------------------------------------------------------------------------
# ⚠️ 源码已从 E:\doudoudoubao\hub 并入本仓库 backend\hub\（2026-10-16）。
#    但**运行时数据**（accounts/ 账号凭据、output/ 产物 191M、logs/、tmp/ 122M、
#    doubao2api/ 逆向库、doubao-nomark/）仍留在 E:\doudoudoubao —— 那些是
#    数据不是代码，搬进来会污染仓库（而且凭据不该进版本库）。
#
#    所以 PROJECT_ROOT 改成「可覆盖、默认仍是数据所在目录」：
#    · 环境变量 DOUBAO_PROJECT_ROOT 优先
#    · 其次按本文件上两级的**上一级**去找 E:\doudoudoubao（并进仓库前的位置）
#    · 都没有才退回本文件的相对推导（首次部署到别的机器时用）
_HERE = Path(__file__).resolve().parent          # …\backend\hub
def _detect_project_root() -> Path:
    env = os.environ.get("DOUBAO_PROJECT_ROOT")
    if env:
        return Path(env)
    # backend/hub → backend → <repo>；原位置是 <repo 上一级>\doudoudoubao
    # ⚠️ **不写死盘符**（用户 2026-11-17：「开源，要符合所有电脑」）：
    #   以前硬编码具体盘符，别人机器上没有那个盘就白找。
    #   改成「仓库同级 + 常见盘符下同名目录」逐个探测。
    cands = [_HERE.parent.parent / "doudoudoubao"]
    for _d in "CDEFG":
        cands.append(Path(f"{_d}:" + os.sep) / "doudoudoubao")
    for cand in cands:
        if (cand / "accounts").is_dir() or (cand / "doubao2api").is_dir():
            return cand
    return _HERE.parent.parent


PROJECT_ROOT = _detect_project_root()
# ⚠️ 源码目录固定是「本文件所在的上级」（= backend），**不要**用 PROJECT_ROOT 推 ——
#    否则并入仓库后 hub 会去 E:\doudoudoubao 找一份**旧源码**，改这边不生效。
SOURCE_ROOT = _HERE.parent
ACCOUNTS_DIR = PROJECT_ROOT / "accounts"                # 账号池数据根目录
ACCOUNTS_DB = ACCOUNTS_DIR / "accounts.json"            # 账号池状态文件
OUTPUT_DIR = PROJECT_ROOT / "output"                    # 生成视频输出目录
LOGS_DIR = PROJECT_ROOT / "logs"                        # 运行日志
TMP_DIR = PROJECT_ROOT / "tmp"                          # 上传/任务临时文件

# 基座项目路径（逆向库，进程内直接 import）
# ⚠️⚠️ 优先用**项目内置的副本** `backend/vendor/doubao2api`
#    （用户 2026-11-12：「后续这个项目会放到 GitHub 开源，别人也可以正常使用」）：
#    桌面版打包时 extraResources 只带 backend/frontend/assets，
#    **不带** E://doudoudoubao —— 别人装完根本没有逆向库，生图直接不可用。
#    → 把修好的副本（SeiShonagon520/doubao2api 0.2.0 + 本地补丁）放进 backend/vendor，
#      随包发布；找不到内置副本时才回退到开发机的老位置。
#    ⚠️ 许可：doubao2api 是 **Apache License 2.0**，
#       许可证原文已随附在 backend/vendor/doubao2api_LICENSE。
_VENDOR_DIR = _HERE.parent / "vendor"          # backend/vendor
if (_VENDOR_DIR / "doubao2api" / "client.py").exists():
    DOUBAO2API_DIR = _VENDOR_DIR
else:
    DOUBAO2API_DIR = PROJECT_ROOT / "doubao2api"
NOMARK_DIR = PROJECT_ROOT / "doubao-nomark"
PYTHON_EXE = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"

# Web 服务
WEB_HOST = "127.0.0.1"
# ⚠️⚠️ 默认 **8100**（2026-10-21 用户：「不是全部调整到 8100 了吗，怎么还有残余在 8000」）。
#   hub 已并入主进程、挂在主服务的 `/hub` 前缀下，所以它自己的"地址"就是 8100。
#   只有「hub 没能挂载、退回独立进程」时才需要单独占一个端口 ——
#   那种情况由 `hub_manager` 显式传环境变量 `DOUBAO_HUB_PORT`，不会和这里冲突。
WEB_PORT = int(os.environ.get("DOUBAO_HUB_PORT", "8100"))


def account_dir(account_id: str) -> Path:
    """单个账号的隔离目录（会话文件都存这里）。"""
    return ACCOUNTS_DIR / account_id


def session_file(account_id: str) -> Path:
    """账号会话文件（doubao2api 的 .doubao_session.json 格式）。"""
    return account_dir(account_id) / ".doubao_session.json"


# ---------------------------------------------------------------------------
# 生成参数
# ---------------------------------------------------------------------------
VIDEO_TIMEOUT = float(os.environ.get("DOUBAO_VIDEO_TIMEOUT", "600"))  # 单次生成最长等待（秒）
HEARTBEAT_SEC = 10.0          # 生成等待期的心跳日志间隔
DOWNLOAD_TIMEOUT = 120.0      # 视频下载超时（秒）

# 豆包网页端时长字段名。抓包确认前的候选字段，按序注入 content_dict；
# 若实测 4-10s 不生效，把 DOUBAO_DURATION_FIELD 改成抓包到的字段名即可。
DURATION_FIELD = os.environ.get("DOUBAO_DURATION_FIELD", "duration")
# 时长档位：**统一 4-30 秒**（用户 2026-10-17 要求）。
# 以前按模型分两档（2.0 只有 4-10、2.5 才有 4-30），前端滑块跟着变，
# 用户切个模型就把选好的 15 秒悄悄改回 10 秒 —— 体验上就是「选了又变」。
# 现在不再按模型限制；豆包若不支持某个档位，会在提交时报错（错误会原样透出）。
DURATION_CHOICES = tuple(range(4, 31))    # 4-30 秒
DURATION_CHOICES_25 = DURATION_CHOICES    # 兼容旧引用，语义同「全部档位」
# 画布「视频参数」面板里的比例选项（与 frontend nodes.tsx 的 RATIOS 一一对应）。
# ⚠️ 以前这里只允许 16:9 / 9:16 / 1:1，而前端能选 4:3 / 3:4 / 21:9 / Auto ——
# 用户选了就 400「比例仅支持…」，正是「胶囊上选了却传不进去」的一类。
# `auto` = 让豆包自己决定，此时**不往文本/payload 里写比例**（见 video_v2._text_message）。
RATIO_CHOICES = ("auto", "16:9", "4:3", "1:1", "3:4", "9:16", "21:9")
VIDEO_MODEL = os.environ.get("DOUBAO_VIDEO_MODEL", "seedance_v2.0")  # 默认 Seedance 2.0 Fast
VIDEO_MODEL_CHOICES = {
    "seedance_v2.0": "Seedance 2.0 Fast（默认/快速）",
    "seedance_v2.5": "Seedance 2.5（最长 30 秒）",
    "seedance_v2.0_std": "Seedance 2.0（标准/进阶，2倍消耗）",
    "seedance_v2.0_mini": "Seedance 2.0 Mini（日常）",
}

# 参考图相关限制（来自 DoubaoManager 2026-07 抓包：图生最多 9 张图）
MAX_IMAGE_ATTACHMENTS = 9          # 一次生成最多携带的参考图数量
VIDEO_EXTRACT_FRAMES = 3           # 导入视频最多抽取的帧数（首/中/尾）
MAX_REF_IMAGES_WITH_VIDEO = MAX_IMAGE_ATTACHMENTS - VIDEO_EXTRACT_FRAMES  # 6
REF_ROLES = ("参考图", "人物", "场景", "音色")  # 可选的角色标注

# ---------------------------------------------------------------------------
# 风控参数（账号风险治理的默认值，均可在添加账号时覆盖）
# ---------------------------------------------------------------------------
# ⚠️ 额度口径已改（2026-10-17）：**工作台不再提前拦截，额度以豆包真实反馈为准**。
#
# 原来的 `DAILY_VIDEO_QUOTA = 3` 是我们自己拍的上限，它会在**豆包还没说不行的时候**
# 就把账号判死 —— 实测后果：用户明明还能在豆包正常生图，工作台却报
# 「没有可用且已登录的豆包账号」（HTTP 400），图根本发不出去。
#
# 豆包的真实额度**无法预先查询**（doubao2api 也只有个 `video_quota_exceeded`
# 布尔标记，那是曾经报错才置位的），只有在豆包真的返回
# 「今日生成次数已达上限 / 额度已用尽」时才知道 —— 那个信号由
# `runner._is_quota_exhausted()` → `pool.mark_quota_exhausted()` 捕获，
# 会把该账号当日置为不可用。这才是**豆包的真实额度**。
#
# 所以这里改成「不拦截」的大值：剩余量永远 > 0，工作台只负责轮转和节流；
# 到底能用多少次，豆包说了算。两个 kind 分开计数，避免生图吃掉视频额度。
DAILY_VIDEO_QUOTA = 9999      # 视频：不提前拦截（真实额度由豆包拒绝时反馈）
DAILY_IMAGE_QUOTA = 9999      # 图片：不提前拦截（豆包生图额度明显更宽松）
MIN_INTERVAL_SEC = 60         # 同一账号两次生成之间的最小间隔
JITTER_SEC = 30               # 在最小间隔之上附加的随机抖动上限（秒）
CAPTCHA_COOLDOWN_HOURS = 6    # 触发风控验证码后的隔离时长（小时）
FAIL_COOLDOWN_HOURS = 2       # 连续失败达阈值后的隔离时长（小时）
FAIL_QUARANTINE_THRESHOLD = 3 # 连续失败几次后隔离
QUOTA_RESERVE = 0             # 不保留余量，额度全部可用
