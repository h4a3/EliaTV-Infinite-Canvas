# 免费模型接入画布「模型设置」— MVP 方案

> 状态：**待用户确认，尚未动手**（用户要求先定方案）
> 调研日期：2026-10-16

---

## 一、调研结论：可直接复用的 GitHub 项目

| 项目 | 做什么 | 能否直接用 |
|---|---|---|
| **[anxkhn/free-kilo-gateway](https://github.com/anxkhn/free-kilo-gateway)** | 把 **Kilo Gateway 的免费模型**批量写进 `~/.config/opencode/opencode.json`；`node patch.js` 一条命令拉取最新列表 + **逐个健康检查**（问 "what is 2+2"，答错/超时就剔除）；README 里有**带 Context / Output / 特性**的模型表（每天自动更新） | ✅ **主选**。健康检查逻辑和模型表都可以直接搬 |
| [SYKhayyat/opencode-config](https://github.com/SYKhayyat/opencode-config) | 5 家免费额度（Z.ai/GLM 免过期、NVIDIA Build ~5000 credits、Mistral 10 亿 token/月、Google AI Studio、ModelScope 2000 次/日） | ✅ 作为**第二来源**（补 GLM / Mistral / Google） |
| [pypeaday/dotfiles](https://pypeaday.github.io/dotfiles/tools/opencode) | OpenCode **Zen** 免费模型（`opencode/*`，无需 Key） | ⚠️ Zen 只能给 OpenCode 用，**我们接不到**（它是 opencode 内部的 endpoint），除非它同时暴露 OpenAI 兼容网关 |

**结论：走 OpenAI 兼容协议接 Kilo Gateway + 免费 Key 供应商**，这是唯一能进我们画布的路径。

---

## 二、「原生 200K → 改 JSON 提到 550K」的机制

这不是玄学，是 **opencode.json 里 `limit.context` 是本地声明值**，客户端只按它做截断/预算：

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "provider": {
    "kilogateway": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "Kilo Gateway",
      "options": { "baseURL": "https://kilo.ai/api/openrouter", "apiKey": "sk-..." },
      "models": {
        "z-ai-glm-5-free": {
          "name": "GLM 5 (free)",
          "limit": { "context": 550000, "output": 32000 },   // ← 改这里
          "tool_call": true
        }
      }
    }
  }
}
```

- 上游真实上限低于声明值时，**请求会在服务端被截断或报错** —— 所以要给一个「实测上限」和一个「可覆盖值」两个字段，让用户自己权衡（我们默认填实测值 + 一键切 550K）。
- 我们自己的画布要实现同一件事：**前端不做截断，全靠发给后端的 `limit.context`**（我们已有「自动缩放上下文」逻辑，位置在 `backend/hub/*` 与 `frontend/src/components/*` 的预算计算处）。

---

## 三、模型清单（含 token 输出速度）

来源：`free-kilo-gateway` README（Last updated: **2026-10-16**）

| 模型 | Context | **Output（输出速度上限）** | 视觉 | 备注 |
|---|---|---|---|---|
| Auto Free | 256K | 32K | ✅ | 路由型，自动挑 |
| NVIDIA Nemotron 3 Ultra (free) | 1000K | 65K | — | 旗舰，免费池 |
| NVIDIA Nemotron 3 Super (free) | 262K | **235K** | — | 输出额度最夸张 |
| NVIDIA Nemotron 3.5 Super VL (free) | 1000K | 131K | ✅ | |
| NVIDIA Nemotron 3.5 Lightning (free) | 1000K | 65K | — | 速度型 |
| NVIDIA Nemotron 3 Nano Omni (free) | 256K | 65K | ✅ | |
| NVIDIA Nemotron 3.5 Content Safety (free) | 128K | 8K | ✅ | |
| Thinking Machines Inkling Small (free) | **1048K** | 262K | ✅ | 上下文最大 |
| Dots3-Note Preview (free) | 512K | 460K | ✅ | 输出最大 |
| Stealth Glyph Cluster (free) | 256K | 256K | — | |
| Poolside Laguna S 2.1 (free) | 262K | 32K | — | |
| Poolside Laguna XS 2.1 (free) | 262K | 32K | — | |
| Cohere North Mini Code (free) | 256K | 64K | — | |
| LiquidAI LFM2.5-2.6B (free) | 65K | 8K | — | 小模型 |
| OpenRouter Free Router | 200K | — | ✅ | |

补充（免费 Key 路线，SYKhayyat/opencode-config 实测）：
`zai/glm-4.7-flash` 200K 免过期 · `nvidia/qwen3-coder-480b-a35b-instruct` 262K · `nvidia/z-ai/glm-5.2` 1M · `nvidia/minimaxai/minimax-m3` 1M · `nvidia/deepseek-ai/deepseek-v4-pro` · `mistral/codestral-latest` · `google/gemini-3.7-flash` · `modelscope/Qwen/Qwen3-Coder-30B-A3B-Instruct` 262K

---

## 四、我们代码的落点（已核对）

| 位置 | 现状 | 改动 |
|---|---|---|
| `backend/custom_models.py` | 模型表字段：`id/name/kind/base_url/api_key/model/note/use_env_proxy` | 加 `context` / `output` / `vision` / `free_tier` / `speed_tps`（可选，实测填） |
| `backend/routers/custom_models.py` | `GET /api/custom-models`、`GET /api/custom-models/presets`、`POST /test` | `presets` 增加 **「免费模型」分组**；`POST /import-free` 批量导入 |
| `backend/custom_models.py` | 调用走 OpenAI 兼容 | 免费网关的 base_url 归一化（Kilo / OpenRouter 域名别名） |
| `frontend/src/components/CustomModels.tsx` | 供应商列表 + 详情（Base URL / Key / 已接入模型） | 加「从免费模型库一键导入」按钮 + 每行显示 `上下文 / 输出 / 视觉` 徽章 |
| `frontend/src/components/SettingsModal.tsx` | 模型设置入口 | 加一个分组页签 |
| `frontend/src/store.ts` | `IMAGE_MODELS` / `VIDEO_MODELS` 硬编码 | 免费模型**不进这两个常量**，统一走 `custom:<id>`（已有 `imgModelLabel` / `CUSTOM_MODELS_CACHE_KEY` 机制 ✓） |

---

## 五、MVP 范围

### 做（第一阶段，约 1~2 天）

1. **数据模型扩字段**
   `custom_models` 表加 `context` / `output` / `vision` / `free` 四个列（SQLite `ALTER TABLE`，老数据给默认值）。

2. **免费模型目录（内置清单，不联网也能用）**
   把上面第三节的 15 个 Kilo 模型 + 免费 Key 路线做成一份内置 JSON（`backend/free_models.json`），带 `context` / `output` / `vision` / `note`。
   —— 先**不接实时拉取**，避免 MVP 阶段依赖第三方 API。

3. **`POST /api/custom-models/import-free`**
   传 `{ provider: 'kilogateway' | 'zhipu' | 'nvidia' | ..., api_key }` →
   批量写入模型记录 → 返回成功/失败清单（失败的按「需要登录/额度耗尽」标注，**不阻断**）。
   本质就是把 `free-kilo-gateway/patch.js` 的逻辑搬过来。

4. **「上下文放大」开关**
   导入时默认写**实测 context**；UI 上给一个输入框可改成 `550000`，并在旁边标注
   「⚠️ 超过服务端真实上限可能被截断/报错」。

5. **UI：模型设置里加「免费模型」分组**
   - 一键导入（选供应商 → 填 Key → 导入）
   - 列表每行徽章：`上下文 256K` `输出 32K` `视觉`
   - 行内「测速」按钮 → 调 `POST /api/custom-models/{id}/test` 测**首 token 延迟 + tokens/s**，把实测值写进 `speed_tps`

### 不做（明确排除）

- ❌ 不做 OpenCode Zen（拿不到 OpenAI 兼容端点）
- ❌ 不做 OAuth / 账号池（那是另一条路）
- ❌ 不做模型自动路由 / 故障转移
- ❌ 不改生图/视频通道（免费模型这轮只服务**文本**类任务：写提示词、脚本拆解、标签、批量表）

---

## 六、实施步骤

1. 建表 + 扩字段（`backend/db.py` 迁移 + `custom_models.py`）
2. 写 `backend/free_models.json`（15 条，含 context/output/vision）
3. `POST /api/custom-models/import-free`（照搬 patch.js 的健康检查）
4. `CustomModels.tsx` 加「免费模型」页签 + 徽章 + 测速按钮
5. 补 `speed_tps` 实测（先手填几个常见的，其余留空）
6. 测试 `tests/verify_free_models.py`：导入 → 列表带徽章 → 测速 → 上下文改写生效

---

## 七、风险与已知坑

| 风险 | 应对 |
|---|---|
| 免费额度随时变（模型下线/收费） | 沿用 patch.js 的**健康检查**，失败的自动标记失效，不自动删（让用户看到原因） |
| 声明 550K 但服务端只给 200K | 超限时降级截断并**回退到实测值**，别让整次请求失败 |
| 免费模型可能被用于训练你的数据 | UI 上写明提示（用户自己的画布内容会发出去） |
| Kilo/OpenRouter 域名别名重复建供应商 | 复用 `custom_models.py` 里已有的 base_url 归一化逻辑 |
| `kind` 只有 image/audio 等 | 文本类模型统一 `kind: 'text'`，前端 `imgModelLabel` 那套要能显示它 |

---

## 八、需要你拍板的三件事

1. **这轮只接文本类模型**（提示词/脚本/标签），还是生图、视频也要接免费通道？
2. **上下文放大**：默认给实测值（稳），还是默认给 550K（激进）？
3. **要不要测速**：MVP 里做「首 token 延迟 + tokens/s」实测并入库，还是先只显示官方 Output 上限？
