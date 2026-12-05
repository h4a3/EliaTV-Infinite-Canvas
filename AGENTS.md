# AGENTS.md

本文件是本仓库（EliaTV / AI 无限画布工作流）中 **AI、自动化工具和协作者**的工作约定。
用户当前的任务优先于本文件；本文件优先于个人习惯。
**所有结论必须能回溯到代码、配置、测试、日志或运行现象 —— 不用记忆或历史印象替代现状。**

---

## 1. 项目边界

仓库由几个边界清晰、可独立运行的单元组成：

| 单元 | 技术栈 | 入口 | 责任 |
| --- | --- | --- | --- |
| `frontend/` | Vite + React 19 + React Flow 12 + Tailwind | `src/main.tsx`、`src/pages/Editor.tsx` | 画布 UI、节点交互、状态管理、调用后端接口 |
| `backend/` | Python 3.12 + FastAPI + SQLite | `backend/app.py`（`-m backend.app`，监听 **:8100**） | HTTP 契约、任务编排、持久化、对外部模型发起调用 |
| `backend/hub/` | Python（豆包协议适配） | 进程内挂载到 8100（也支持独立跑在 8000） | 豆包 Seedance 生成、会话轮询、账号调度 |
| `tests/` | Python + Playwright | `tests/verify_*.py`、`tests/audit_*.py` | 自检与回归脚本（**不是** pytest 用例） |
| `data/` | 运行时 | `data/workbench.db`、`data/files/`、`data/skills/` | 全部业务数据，**不提交** |
| `E:\doudoudoubao\` | 外部 | `accounts/`、`output/` | 豆包账号、cookies、浏览器 profile，**不提交** |

⚠️ **代码真源在 `E:\EliaTV-Infinite-Canvas`**。WorkBuddy 会话工作区可能是另一个 worktree、
内容落后。**改功能必须在真源改**，否则用户看不到。

---

## 2. 开始工作前

1. 先读任务涉及的入口、调用方、相邻测试和配置；**先理解现状，再决定是否抽象**。
2. `git status --short`：不覆盖、不回滚、不清理**非本次产生**的改动。
   不使用 `git reset --hard` / `git checkout --` / 宽范围删除。
3. 先定边界：属于前端还是后端？属于 HTTP 契约、业务编排、还是数据访问？
   新增 helper 必须消除真实重复或隔离明确协议，**不能只透传参数**。
4. 注释只解释**非直观算法、核心入口、安全/幂等边界、降级原因**，
   以及「为什么不能改回去」——本仓库大量注释都是踩坑记录，**改代码时不要删掉它们**。
5. 不要删除 `.workbuddy/`（项目记忆与配置）。

---

## 3. 目录职责与依赖方向

### 前端（`frontend/src/`）

- `pages/`：路由页面。`Editor.tsx` 是画布主页（**最大最核心**），页面负责协调流程。
- `components/`：跨页面复用组件。`nodes.tsx` 是**所有节点类型的总库**（含视频/图片/文本/音频），
  体量很大，改动前先按类型定位清楚是哪一段。
- `src/` 根目录的 `*.ts/tsx`：**模块级单例**与服务层——
  `api.ts`（唯一 HTTP 出口）、`store.ts`（全局状态）、`genProgress.ts`（生成进度）、
  `submitGuard.ts`（提交幂等）、`anchoredPanel.ts`（浮层定位）、`useConfirm.tsx`（确认框）等。
- `canvas/`：画布算法。

### 后端（`backend/`）

- `routers/`：HTTP 契约（入参校验、错误码、响应）。**不写复杂业务**。
- `hub/`：豆包协议适配与账号池（`runner.py`、`video_v2.py`、`server.py` 等）。
- `db.py`：**唯一** SQLite 访问入口（`query` / `query_one` / `execute`）。
  ⚠️ 任何直接 import 后使用前都必须先 `db.init()`，否则 assert 失败。
- `upstream.py`：外接模型统一调用层（限流、重试、超时）。业务模块**不要自己 `httpx.post`**。
- `custom_models.py`：外接模型的配置与各协议实现（生图/生视频/语音/对话）。
- `delivery.py`：下载交付可靠性（idle 检测 + 有限重试 + 付费错误的行动指引）。
- `task_poller.py`：hub 任务状态 → 本地 `tasks` 表的同步。

调用链保持为：
`HTTP → routers/ → (hub_client / upstream / custom_models) → db`
需要调上游时只经过 `hub_client` / `upstream` / `custom_models`，**不要新增旁路**。

---

## 4. 生成链路（本仓库最硬的规则）

生成是**付费且非幂等**的操作，所有相关改动都必须满足下面几条。

### 4.1 幂等三件套
- 请求带 `client_op_id`（一次「点击周期」内稳定，成功后清空）。
- 后端同时校验 **`client_op_hash`**（请求体 sha256）：
  同 id + 同指纹 → 返回既有任务；**同 id + 不同指纹 → 409 `operation_conflict`**。
- 幂等键**必须持久化在节点 meta**（`taskClientOperationId`），不能只放 `useRef`——
  刷新即丢，而「发出去了、响应没回来」恰恰最常伴随刷新。

### 4.2 提交状态机
`submitting → accepted | rejected | unknown`（`frontend/src/submitGuard.ts`）
- `submissionAcceptanceUnknown(err)`：**无状态码 / 408 / 5xx ⇒ unknown**
- `unknown` → **保留 op id**，重试复用同一提交（后端去重，不会重复生成/扣费）
- `rejected`（4xx）→ **清掉 op id**，下次才是新任务

### 4.3 绝不重复发给上游
- 只重试**连接阶段**失败 + 429：`hub/net.is_connect_stage_error()`。
  `server disconnected` / `connection reset` / 读响应体失败 **一律不重试**（请求已发出）。
- 带 `no_retry=True` 的异常，`run_with_retry` 一次都不重试。
- 付费生成调用 `upstream.call(..., idempotent=False)`：5xx 不重试。
- 「提示词已送达豆包」之后（`delivered=True`）**禁止回退旧版协议重发**。

### 4.4 结果落库
视频结果必须写进 `files` 表并绑定到节点才算成功；
「上游返回成功但没有视频数据」要给出可行动的诊断，不能静默成功。

---

## 5. 前端 API 与状态合同

- **唯一的 HTTP 出口是 `src/api.ts`**（`api.get/post/put/patch/del/upload`）。
  `handle()` 会把 `resp.status` 和 `detail` 挂到 Error 上 —— 判「结果未知」靠它。
- 不用 `fetch` 直连业务接口（图片/媒体 blob、SSE 除外）。
- **不可逆操作一律用 `useConfirm.tsx` 的 `askConfirm`**，不用原生 `confirm/prompt`。
- 全局面板/弹层的状态放 `store.ts`，不要塞在页面组件的临时 state 里。
- **模块级状态改动不会触发重渲染** → 必须配 `xxxSubs` 订阅主动通知
  （见 `genProgress.ts`、`submitGuard.ts`、`FlowEdge.tsx` 的 `flowSubs/interactSubs`）。
- 判断「任务在跑」用后端任务 id（图片节点 `pendingTask`、视频节点 `taskId`），
  **不要用 `genBusy`**（POST 一返回就关）。

---

## 6. 画布与 UI 规则

- 主题切换是 `<html data-theme="light|dark|libtv|oii">` **属性**，不是 class。
  颜色/圆角/阴影用 CSS 变量，不要在组件里散落字面色值。
- **浮层（工具条、弹出菜单）不能被「点空白清选」波及**。
- **面板开合的经典陷阱**：面板「点外面关闭」用 `mousedown`、锚点按钮开关用 `click`，
  `mousedown` 先执行 → 按钮里读到的是已被改掉的旧值。
  ✅ 按钮用显式赋值 `setOpen(!open)`，面板 mousedown 里排掉锚点 `if (anchorRef.current?.contains(t)) return`。
  ⚠️ `el.click()` 测不出来（不触发 mousedown），只能用真实鼠标。
- **垂直定位一律用 CSS `bottom`**（`useAnchoredPanelPos`），不要在 JS 里算 `top`
  （面板高度受 max-height 影响 → 自反馈循环 → 逐帧抖动）。
- React Flow 在 **loose 模式**下会把 source/target 端口合并后取 `handles[0]` →
  原生连接线锚点永远在右侧。项目已用 CSS 藏掉原生线、改由自绘 `ConnectPendingLine` 画，
  **不要恢复原生线**，除非先给端口加 `id`。
- 连线流光的判据是 `<g class="cv-comet">`（内含 `.cv-dash` + `.cv-comet-run`）。
  **旧的 `.cv-flow path` 标记已不存在**，照旧查会永远返回 0 → 全部误报「没流动」。
- 造测试节点时提示词字段是 **`data.content`**（不是 `data.prompt`）。
- **Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining.**
  **避免不必要的辅助标签与说明。让布局本身发挥解释作用。**
  —— 能用结构、间距、层次表达的关系，就不要再加一行小字去解释；
  界面上每多一个标签/说明，都是在告诉用户「这个布局没说明白」。

---

## 7. 本地开发与数据

- 启动：双击 `start.bat`，或 `cd E:\EliaTV-Infinite-Canvas && .venv\Scripts\python.exe -m backend.app`
  （同进程挂载 hub，只占 8100）。
- **前端改完必须 `cd frontend && npm run build`** —— 后端 serve 的是 `frontend/dist`，
  不 build 等于没改。`vite build` 在 Windows 报 `[safe-delete] ... aborted` 是**文件锁**，不是编译失败。
- **后端改完必须重启进程**才生效。
- ⚠️ 在 Bash 工具里用 `&` / `nohup` 起的后端**会随 shell 退出被杀** → 用后台任务方式启动。
- 数据全在 `data/`；`.venv/`、`dist/`、数据库、上传文件、`.env`、真实密钥**都不提交**。
- 豆包账号在 `E:\doudoudoubao\accounts\accounts.json`；账号有限流冷却（`cooldown_until`），
  **先看账号状态再判断「生成失败」是代码问题还是上游问题**。

---

## 8. 验证纪律

- Python 脚本统一用 **`.venv/Scripts/python.exe`** 跑（不要用系统 python）。
- 已有回归脚本（`tests/`）：改动相关链路时至少跑对应的那几个：
  - `audit_generation_paths.py` —— 只读静态审计（路由装饰器 / 关键字参数 / 幂等键 / 重试）
  - `verify_func_signatures.py` —— 函数体用了 `on_*` 但签名没有（运行到才炸）
  - `verify_retry_semantics.py` —— 可重试判据、`no_retry`、`idempotent=False`
  - `verify_operation_fingerprint.py` —— 请求体指纹与 409
  - `verify_submit_state_persist.py` —— 提交状态持久化（**不消耗豆包额度**）
  - `verify_console_clean.py` —— 打开画布，控制台 error / 未捕获异常 / 失败请求必须为 0
  - `verify_shared_file_*` / `verify_file_hide_rules.py` —— 文件与节点的引用完整性
- **不要在自检里消耗豆包额度**：能拦截就用 Playwright `route.abort()` / `fulfill()`；
  只测本地链路时不要真发上游请求。
- ⚠️⚠️ **自检脚本绝不能 POST `/api/generate/*`**（`/api/generate/video`、`/api/generate/image`、
  `/api/custom-models/generate-audio`）—— 那是**真的**给豆包发请求：扣额度、**占住账号槽位**，
  还会让用户在自己的画布上生成不了。
  要验证「去重 / force / 幂等」这类判据，**抽成纯函数后做函数级断言**
  （见 `content_dedupe_enabled`、`admit_operation`），不要打真实接口。
  ⚠️ 别看「豆包当前限流所以不会扣到额度」——账号一恢复就会真发生（2026-10-24 踩过）。
- 判据必须能区分「代码 bug」和「上游限流 / 审核 / 账号冷却」。
- UI 改动尽量用浏览器实测：关键路由、明暗主题、弹窗、空态、核心交互。
  不能验证时在交付里说明替代依据，**不要把「读了代码」写成「验证通过」**。
- ⚠️ 测拖拽时**拖拽中途不要截图**（会打断指针捕获 → 误报「没建边」）。
- 同类失败连续三次就停下：记录现象、已排除项、新假设，再换路径或问用户。

---

## 9. 文档与交付

- 记忆写在 `.workbuddy/memory/`：日常追加 `YYYY-MM-DD.md`，
  长期有效的约定写 `MEMORY.md`（保持精简，别写流水账）。
- 根 `README.md` 只保留定位、能力概览、启动方式；细节进代码注释或专门文档。
- 改接口、数据表、字段、错误码时**同步更新调用方与注释**，不要只改一边。
- 交付说明里要如实写：改了什么文件、验证了哪些、**哪些没验证及原因**、遗留风险。
- **AI 代理不主动合并、不发版**；需要时由项目负责人明确授权。
- 交付前自查清单：
  1. 改动是否聚焦（没有顺手改无关模块）
  2. 调用方与类型是否同步（`npx tsc --noEmit` 通过）
  3. 幂等 / 权限 / 数据归属是否完整
  4. 前端是否已 `npm run build`、后端是否已重启
  5. 相关回归脚本是否跑过、结果如何
  6. 有没有留下测试残留（临时 skill、临时画布、临时文件、临时设置项）
  7. 有没有密钥 / 本机路径 / 账号信息泄漏到代码或日志
