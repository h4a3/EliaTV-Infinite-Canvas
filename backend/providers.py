# -*- coding: utf-8 -*-
"""预设供应商目录。

添加供应商时展示这份目录：选一个就自动填好 Base URL、图标与**渠道分层**，
用户只需填 API Key 和模型名即可。

## 分组口径（对齐 BeefTV 的渠道分层）

BeefTV 的「模型配置」不是一份厂商清单，而是按**渠道形态**分：
官方算力渠道（一键连接）/ 个人渠道（自填 Base URL）/ 本地模型渠道。
设置页照它的语义分成三块展示，这里的 `tier` 决定新供应商落在哪一块：

    free  → 「免费模型 & 本地部署」
    local → 「免费模型 & 本地部署」
    api   → 「API 导入的模型」

分组顺序也照 BeefTV 的习惯：能白嫖/零成本的在前，要花钱的在后。

⚠️ **只放能真跑通的 OpenAI 兼容端点**。
BeefTV 还支持即梦 AK/SK、RunningHub 工作流这类**专有协议**，它们要靠协议插件
才能调通；这边没有对应插件，放进来只会让用户填完发现用不了 —— 所以不放。
真要接，先去 `plugins/<id>/manifest.json` 写一个协议插件。
"""

# icon 字段是**首字母/标识**（界面用它画方块徽标），不是图片路径
PRESET_GROUPS: list[dict] = [
    {
        "group": "免费额度",
        "tier": "free",
        "note": "免费额度随时会变，失效了换一个或填自己的 Key",
        "items": [
            {"id": "agnes", "name": "Agnes 免费池",
             "base_url": "https://apihub.agnes-ai.com/v1", "icon": "Ag"},
            {"id": "modelscope", "name": "ModelScope（魔搭）",
             "base_url": "https://api-inference.modelscope.cn/v1", "icon": "MS"},
            {"id": "google-ai-studio", "name": "Google AI Studio",
             "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "icon": "G"},
            {"id": "openrouter-free", "name": "OpenRouter（:free 模型）",
             "base_url": "https://openrouter.ai/api/v1", "icon": "OR"},
        ],
    },
    {
        "group": "常用云厂商",
        "tier": "api",
        "note": "填 Base URL + API Key 即可用",
        "items": [
            {"id": "openai", "name": "OpenAI",
             "base_url": "https://api.openai.com/v1", "icon": "O"},
            {"id": "gemini", "name": "Google Gemini",
             "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "icon": "G"},
            {"id": "anthropic", "name": "Anthropic",
             "base_url": "https://api.anthropic.com/v1", "icon": "A"},
            {"id": "volcengine", "name": "火山方舟",
             "base_url": "https://ark.cn-beijing.volces.com/api/v3", "icon": "V"},
            {"id": "aliyun-cn", "name": "阿里云百炼（中国）",
             "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "icon": "A"},
            {"id": "aliyun-intl", "name": "阿里云百炼（国际）",
             "base_url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "icon": "A"},
            {"id": "deepseek", "name": "DeepSeek",
             "base_url": "https://api.deepseek.com/v1", "icon": "D"},
            {"id": "kimi", "name": "Kimi",
             "base_url": "https://api.moonshot.cn/v1", "icon": "K"},
            {"id": "minimax", "name": "MiniMax",
             "base_url": "https://api.minimaxi.com/v1", "icon": "M"},
            {"id": "openrouter", "name": "OpenRouter",
             "base_url": "https://openrouter.ai/api/v1", "icon": "OR"},
            {"id": "siliconflow", "name": "SiliconFlow",
             "base_url": "https://api.siliconflow.cn/v1", "icon": "S"},
            {"id": "xai", "name": "xAI",
             "base_url": "https://api.x.ai/v1", "icon": "X"},
        ],
    },
    {
        "group": "本地与自建",
        "tier": "local",
        "note": "跑在本机的 OpenAI 兼容服务，不需要 Key",
        "items": [
            {"id": "ollama", "name": "Ollama（本机）",
             "base_url": "http://127.0.0.1:11434/v1", "icon": "◍"},
            {"id": "lmstudio", "name": "LM Studio（本机）",
             "base_url": "http://127.0.0.1:1234/v1", "icon": "LM"},
            {"id": "vllm", "name": "vLLM / 自建服务",
             "base_url": "http://127.0.0.1:8000/v1", "icon": "v"},
        ],
    },
    {
        "group": "其他",
        "tier": "api",
        "note": "",
        "items": [
            {"id": "custom", "name": "创建自定义供应商", "base_url": "", "icon": "+"},
            {"id": "zhipu-coding", "name": "BigModel Coding Plan",
             "base_url": "https://open.bigmodel.cn/api/coding/paas/v4", "icon": "✦"},
            {"id": "zai-coding", "name": "Z.ai Coding Plan",
             "base_url": "https://api.z.ai/api/coding/paas/v4", "icon": "Z"},
            {"id": "mimo", "name": "Xiaomi MiMo", "base_url": "", "icon": "X"},
        ],
    },
]


def presets() -> list[dict]:
    """给前端用的预设列表（副本，避免前端改到常量）。"""
    return [dict(g, items=[dict(i) for i in g["items"]]) for g in PRESET_GROUPS]
