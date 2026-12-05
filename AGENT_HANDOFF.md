# AI 无限画布工作台 · 交接文档

> 交接时间：**2026-10-11**（上一版：2026-08-31）
> 项目目录：`E:\EliaTV-Infinite-Canvas`
> 状态：**后端完成并冒烟通过；前端已构建；豆包视频生成、豆包生图（含多参考图）全链路已实测通过；剩余 DeepSeek 真机待用户配合**
> Git：`master` 分支，无 remote

---

## 一、项目是什么

本地网页端「AI 无限画布工作台」：

- 多画布管理，无限平移缩放画布
- 四类节点：**文本 / 图片 / 视频 / 音频**；右键或双击空白处弹出「添加节点」菜单
- 文本节点：手动编写、**AI 生成分镜提示词**（DeepSeek）、**图片反推提示词**（豆包识图）
- 图片节点：上传、**豆包 Seedream 5.0 Lite 生图（含多参考图图生图 / 自动去水印 / 历史图）**
- 视频节点：**豆包 Seedance**（网页端免费，走本机 hub）
- 侧边栏：DeepSeek **网页端**对话，多账号、持久 profile、多项目隔离
- 设置页：**主界面与编辑器均可打开**，4 个 Tab（工作流总览 / 外观 / 豆包账号 / DeepSeek）
- 画布交互：**Shift 框选 → 选中项合并成「一个大节点」→ 拖右下角小点松手弹菜单**（删除 / 生成视频节点 / 新增图片节点）、**Ctrl+Z / Ctrl+C / Ctrl+V**
- **所有画布内容 / 上传文件 / 生成媒体落 SQLite + 磁盘，刷新退出不丢**

### 关键决策（已与用户确认）

用户要求「功能稳、UI 美观、长期使用」，选了 **自研外壳**：

- 画布引擎：React Flow（`@xyflow/react` 12，MIT）
- 后端：FastAPI + SQLite，单端口 8100，静态托管前端
- 样式：Tailwind 4 + **CSS 变量双主题**（Windows 浅色 / 深色）
- 复用外部资产（见下），**没有 fork 任何现成画布项目**

### 依赖的外部资产（不在本仓库内）

| 路径 | 用途 |
|---|---|
| `E:\doudoudoubao\hub` | 豆包多账号服务（FastAPI:8000，扫码登录、Seedance 视频、Seedream 生图、SSE 日志）。**注意：本项目已对其 `hub/server.py` 与 `doubao2api` 做过改动（多参考图），见第五节** |
| `E:\doudoudoubao\doubao2api` | 豆包逆向客户端库（`client.py` / `browser_client.py`） |
| `E:\DeepSeek Web\seedance2.0skill\zh\SKILL.md` | 分镜提示词规范（已内置到 `backend\assets\skill\SKILL.md`） |
| `E:\DeepSeek Web\m-ghfast` | DeepSeek++ 扩展源码（PoW wasm 与接口逆向知识来源） |

---

## 二、架构与端口

```
浏览器 → http://127.0.0.1:8100（本项目，FastAPI 托管 frontend/dist）
             │
             ├─ /api/canvases/*      画布 / 节点 / 连线（SQLite data/workbench.db）
             ├─ /api/files/*         上传图片/音频 + 文件读取（data/files/）
             ├─ /api/generate/video  生成入口（仅 doubao）
             ├─ /api/tasks           任务状态轮询（task_poller 每 3 秒推进）
             ├─ /api/hub/*           代理豆包 hub（127.0.0.1:8000），含生图 / 识图 / 账号
             ├─ /api/logs/events     实时日志 SSE（豆包 + DeepSeek + 系统）
             ├─ /api/deepseek/*      DeepSeek 网页端（Playwright 页内 fetch）
             └─ /api/settings/*      设置读写（key-value JSON）
豆包 hub → http://127.0.0.1:8000（E:\doudoudoubao，由 start.bat 自动拉起）
```

### 启动链路

`start.bat` → 检查 `127.0.0.1:8000` 是否可达 → 不可达则以子进程拉起 `E:\doudoudoubao\start-hub.bat`（`hub_manager.py`）→ 启动 `backend.app`（8100）→ 打开浏览器。

### DeepSeek 接入原理（`backend/deepseek_client.py`）

- 每账号一个 Playwright 持久 profile（`data/ds_profiles/<account_id>/`），每账号一把 asyncio.Lock 串行化
- 登录：弹出**有头**浏览器让用户手动登录 chat.deepseek.com，轮询 localStorage 的 `userToken`
- 对话：页内 fetch `/api/v0/chat/completion`，body `{chat_session_id, parent_message_id, prompt, ref_file_ids}`
- **PoW**：POST `/api/v0/chat/create_pow_challenge` `{target_path}` → wasm（DeepSeekHashV1 / sha3）算 answer → JSON base64utf8 塞进 `X-DS-PoW-Response`
- 图片上传（识图）：FormData POST `/api/v0/file/upload_file`，带 `x-file-size` / `x-model-type`
- SSE 解析：`{p:"response/fragments", o:"APPEND", v:[{type:"THINK"|"RESPONSE", content}]}`

### 豆包视频（`routers/generate.py` + `hub_client.py` + `task_poller.py`）

- `POST /api/generate/video {provider:"doubao"}` → 转发 hub `POST /api/generate`（multipart：prompt/duration/ratio/model/ref_images/ref_roles）
- `task_poller` 每 3s 拉 hub `/api/tasks`，done 后从 hub `/output/<file>` 下载 mp4 落盘 `data/files/`，`file_id` 写回任务表
- 前端视频节点每 3s 查 `/api/tasks?canvas_id=` 按 `source_node_id` 匹配，拿到 `file_id` 即渲染播放器
- hub 模型枚举：`seedance_v2.0`（Fast 默认）/ `seedance_v2.5`（最长 30s）/ `seedance_v2.0_std` / `seedance_v2.0_mini`
- hub 不可达时任务标记 failed，并给出可读提示

### 豆包生图（图生图 / 多参考图）

- 本项目后端 `POST /api/hub/image`，字段：`prompt / ratio（默认 16:9）/ model / ref_file_ids[]`
- 后端按 `ref_file_ids` 读本地文件，用**重复字段** `files=[("ref_images", …), …]` 转发给 hub
- hub `/api/image`：逐张 `upload_image()` 拿 `uri` → 收集 key 列表 → `generate_image(ref_image_key=[...])`
- 去水印：hub 生成后用线程页地址取 `ori_raw` 原图
- 生成结果**新建图片节点并连线**，不覆盖原节点

### 可灵 / MiniMax（已移除）

原 `backend/video_providers.py`（可灵 JWT + MiniMax Hailuo-02 适配，160 行）**已按用户要求整体删除** —— 用户暂无这两个平台的 key，功能用不到。

- 删除范围：`backend/video_providers.py`、`routers/generate.py` 的 kling/minimax 分支、`task_poller.py` 的 `_poll_kling/_poll_minimax`、`routers/settings_api.py` 的 kling/minimax 默认值、设置页「视频生成 API」Tab、视频节点的通道选择器
- 现在 `/api/generate/video` 只接受 `provider="doubao"`，其它值直接 400
- **回退方式**：`tools/backup/video_providers.py.orig.bak` 是原文件；设置页与 poller 的旧实现见 git 历史（`git log -- backend/video_providers.py`）

---

## 三、目录结构

```
E:\EliaTV-Infinite-Canvas
├── .venv/                    # Python 3.12（fastapi/uvicorn/httpx/playwright + chromium）
├── backend/                  # 19 个模块
│   ├── app.py                # 入口：python -m backend.app → 127.0.0.1:8100
│   ├── db.py                 # SQLite（WAL）+ 表结构 + query/execute 工具
│   ├── deepseek_client.py    # Playwright + 页内 JS + PoW wasm
│   ├── hub_client.py         # hub HTTP 封装（base_url 从 settings 读）
│   ├── hub_manager.py        # hub 进程健康检查与自动拉起
│   ├── task_poller.py        # 生成任务轮询（3s）
│   ├── auto_recover.py       # 每 30s 扫描 hub 重启后丢失的任务并重提
│   ├── log_bus.py            # 环形日志缓冲 + SSE 订阅
│   ├── assets/               # skill/SKILL.md、deepseek/sha3_wasm_bg.wasm
│   └── routers/              # canvases / files / generate / hub / logs / deepseek / settings / workflow
├── frontend/src/             # 12 个源文件
│   ├── main.tsx / App.tsx    # hash 路由 #/c/<id>；设置弹窗在 App 全局渲染
│   ├── api.ts / store.ts     # fetch 封装 / zustand（含 theme 持久化）
│   ├── index.css             # 双主题 CSS 变量（--c-* / --sh-*）
│   ├── pages/CanvasList.tsx  # 画布列表 + ⚙ 设置入口
│   ├── pages/Editor.tsx      # 画布编辑器：框选菜单、撤销/复制/粘贴
│   └── components/           # nodes / Sidebar / SettingsModal / FileLibrary / LogPanel / types
├── data/                     # 运行时：workbench.db / files/ / ds_profiles/
├── tools/                    # 排查与回退脚本（cmd-autorun-fix.ps1、retheme_win11_light.py、vartheme_win11.py、backup/）
├── tests/                    # smoke_test.py + 历史调试脚本
└── AGENT_HANDOFF.md          # 本文件
```

---

## 四、前端关键实现（易踩坑处）

### 双主题（CSS 变量）

- 两套变量定义在 `index.css`：`:root`（Windows 浅色）与 `html[data-theme="dark"]`（Windows 深色）
- 命名：`--c-bg / --c-surface / --c-surface-2 / --c-border / --c-border-strong / --c-fg…--c-fg-5 / --c-accent / --c-accent-hover / --c-accent-text / --c-danger / --c-success / --c-warn / --c-hover / --sh-*`
- 切换：`store.setTheme()` 写 `document.documentElement.dataset.theme` + `localStorage['ic-theme']`；`main.tsx` 首屏前套用，避免闪白/闪黑
- 强调色：浅色 `#0078D4` / 深色 `#4CC2FF`
- **有意保留的硬编码色**：`MentionEditor` 的 `@图片N` 6 个彩色标签色、二维码区白底
- 批量替换用 `tools/retheme_win11_light.py`（换 Hex）与 `tools/vartheme_win11.py`（Hex → `var()`）；改完都要 `npm run build`

### 框选 → 拖拽柄 → 功能菜单（`Editor.tsx`）

**交互（2026-10-11 改版，不再自动弹菜单）**：
1. Shift + 左键在空白处拖拽 → 框选（`selectionMode={SelectionMode.Partial}`，**必须**：默认 `Full` 要求把节点完全框住，文本节点又高又大根本选不中）
2. 松手 → 框中的节点**合并显示成「一个大节点」**：虚线包围框 + 左上角「已选中 N 个节点」标签（`selGroup` / `groupBox`）
3. 包围框**右下角有一个拖拽柄小点** → 按住拖动（虚线跟随指针）→ **松手处弹出功能菜单**（`openShiftMenuAt`）
4. 点空白处 → 清空选中，框与小点一起消失

**实现要点**：
- 松手事件 `onSelectionEnd`，选中项用 `rf.getNodes().filter(n => n.selected)` **直读 React Flow 实例**（React state 尚未刷新）
- **框选松手后浏览器会紧跟一次 pane click** → 用 `suppressPaneClickRef` 放行这一次，否则选中框会被立刻清掉
- `groupBox` 是**屏幕坐标**，由 `useEffect` 在 `[selGroup, nodes, viewportTick]` 变化时用 DOM `getBoundingClientRect()` 重算 —— 拖动节点实时跟随，平移/缩放后在 `onMoveEnd` 里 `viewportTick++` 跟随
- 拖拽柄用 **pointer capture**（`setPointerCapture`）保证指针移出小点后仍能收到 move/up；拖动状态另存 `stemDraggingRef`（ref 避免闭包过期），位置存 state 以驱动渲染
- 小点是 ReactFlow 的**兄弟节点**（不在 `.react-flow__pane` 内），所以不会触发 React Flow 的框选/平移

### 自动新建节点的落点（`frontend/src/placement.ts`）

所有「自动新建节点」的入口共用一套落点计算，避免新节点压在已有节点上，同时保证**贴近来源节点**且**落在用户看得见的范围内**：

- `nodeRect(n, zoom)`：节点矩形。**优先 DOM 实测**（`offsetWidth/Height ÷ zoom`，能拿到真实高度，含展开的生成面板），测不到再退回 `data.width/height` 或按类型估计。
- `nodesBounds(nodes, zoom)`：一组节点的整体包围盒（用于把新节点与选区垂直居中）。
- `findFreeSpot(nodes, anchor, size, zoom, view?)`：**四级策略**（越靠前越优先）
  1. 锚点附近（先在同一行向右推进、整行不行再向下换行）**且完整落在视口内** —— 最理想；
  2. **视口内**离锚点最近的空位 —— 源节点/锚点在视口外时用它，保证「用户看得见」：
     用户在看左边，新节点就不会被丢到右边视口外（候选只生成「完整落在视口内」的位置）；
  3. 视口内实在塞不下 → 紧贴**视口右侧外**找位置（用户平移一下就能看到，比丢到远处好）；
  4. 兜底：锚点附近不重叠即可。
  所有候选与已有节点保持 `NODE_GAP = 48` 的间距。
- `currentViewRect(viewport)`：把 React Flow 的 `{x,y,zoom}` 换算成 flow 坐标下的可视矩形（读 `.react-flow` 容器尺寸）。**不传 view 时退化为旧的「仅不重叠」行为**，便于回退。

调用点（5 处，均传入 `currentViewRect(rf.getViewport())`）：

| 入口 | 锚点 |
|---|---|
| 框选菜单「新增图片节点 / 生成视频节点」 | 选区右侧 **56px**、与选区垂直居中 |
| 图片节点 ✨ 生图结果 | 源节点右边缘 + **56px**、垂直居中（`nodes.tsx` 的 `spotRightOf()` 统一算） |
| 文本节点 ✨ 生成分镜提示词 | 同上 |
| 文本节点 👁 反推图片提示词 | 同上 |
| 左栏 / 右键 / 双击空白 添加节点（`addNodeAt`） | 用户指定的位置（被占则自动挪开） |

> 探测步长取**节点尺寸的 55%**（约 176×165）而不是「一整个节点宽 + 间距」：首选位置被占用时只小步挪动，新节点因此仍然贴近来源节点；候选网格 20×14 保证小步长下仍有足够的搜索范围。

> 注意：`addNodeAt` 原来是在 `setNodes` 回调里用「左上角 + 固定 300×180」做碰撞，宽节点仍会互相遮挡；现已统一到 `findFreeSpot`。

### 双击空白添加节点（踩坑）

React Flow **没有** `onPaneDoubleClick` 属性（只有 `onPaneClick` / `onPaneContextMenu` / `onPaneScroll` / `onPaneMouse*`）—— 属性名写错时 TS 会报错但 `vite build` 不跑类型检查，**功能会静默失效**。现在改用容器原生 `onDoubleClick` + `closest()` 排除节点/控件/缩略图/面板。

### 连线锚点（Handle）的可拖动范围

两件事要分清，别只改一个：

| 目的 | 旋钮 | 位置 |
|---|---|---|
| **按住圆点开始拖线**的范围 | `.react-flow__handle::after` 透明伪元素（`inset:-12px`） | `index.css` |
| 拖动中**吸附到目标**的范围 | `connectionRadius={36}`（默认 20） | `Editor.tsx` 的 `<ReactFlow>` |

踩过的坑：

- React Flow 基础样式里 `.react-flow__handle { pointer-events: none }`，**但**渲染时只要节点可连就会常驻 `connectionindicator` 类（`pointer-events: all`）—— 所以 handle 本身一直是可拖的，伪元素热区也能继承到可交互。
- `.canvas-node` 原来是 `overflow: hidden`，而 `<Handle>` 是节点的**直接子元素**、圆点中心正好落在左右边界上 → **圆点被裁掉一半**，既看不清也难点。已改为 `overflow: visible`（内部媒体元素自带 `rounded-lg`，不需要父级裁切）。
- `connectionRadius` 用的是 **flow 坐标**（见 `@xyflow/system` 的 `getClosestHandle`），会随画布缩放变化，所以别设得过分激进。

### 撤销 / 复制 / 粘贴

- 撤销：`nodes/edges` 停止变化 **400ms** 后记快照（最多 60 步）；恢复时**清空"已删除"标记**，否则下次自动保存会把刚恢复的节点又删掉
- 复制：有选中复制选中，没选中复制全部；只重建"两端都在集合内"的连线
- **守卫**：焦点在 `input/textarea` 时不拦截 Ctrl+C/V，否则会抢掉正常的文字复制

### 自动保存

变化停 800ms 写库；视口（viewport）单独节流保存。

---

## 五、对外部 hub 的改动（重要）

本项目为实现**多参考图生图**，改动了外部资产 —— 这三处**不在本仓库内**，重新分发 / 更新 hub 时会被覆盖：

| 文件 | 改动 | 备份 |
|---|---|---|
| `E:\doudoudoubao\hub\server.py` | `/api/image` 支持 `ref_images: List[UploadFile]` 多张参考图；加**退避重试 + 降级**（去 model / 去参考图）；返回加 `ref_count` | `tools\backup\hub_server.py.orig.bak` |
| `E:\doudoudoubao\doubao2api\doubao2api\client.py` | `generate_image` 的 `ref_image_key` **兼容 str 或 list**，列表时逐张生成 `attachments` | 无（可重装库恢复） |
| `E:\doudoudoubao\doubao2api\doubao2api\browser_client.py` | 同上（Lite 客户端路径） | 无 |

**hub 改动后必须重启 hub 才生效**（关掉窗口 → 双击 `start.bat` 会自动重新拉起）。

### 生图错误码参考

| 码 | 含义 | 处理 |
|---|---|---|
| `710022002` | 当前服务访问频繁（风控 / 限流） | hub 自动退避重试（5s / 12s）；并发高时更易触发（视频参考图上传 + 生图同时跑） |
| `710020702` | 系统错误（豆包服务端瞬时故障） | 同上；实测数分钟后自愈 |

错误抛出点：`doubao2api/client.py` 的 SSE `event_type=2005`。
本项目后端**不再重复重试**，只做单次转发（避免与 hub 的重试叠乘），但会检查 `status_code` 并把 hub 的**原始错误文本**透传给前端。

---

## 六、已完成 / 未完成

### 已完成 ✅（本轮新增部分）

- `SettingsModal` 提到 `App.tsx` 全局渲染 —— 修复「设置只在进入画布后才可用」，**主界面同样可打开设置**
- 双主题（Windows 浅色 / 深色）+ 设置里「外观」Tab 切换，改完 `npm run build` 通过
- Shift 框选 → 选中项合并成「一个大节点」（虚线包围框 + 拖拽柄小点）→ 拖小点松手弹菜单：删除节点 / 生成视频节点（多项汇入同一个）/ 新增图片节点
- Ctrl+Z 撤销、Ctrl+C 复制、Ctrl+V 粘贴
- 图片节点参考图体系（框选带入 / 追加 / `@图片N` 指定 / 多张整批发送）
- 多参考图生图四层打通（doubao2api → hub → 本项目后端 → 前端）
- 生图错误透传 + hub 侧退避重试与降级
- **移除「视频生成 API」功能**：设置页去掉该 Tab、视频节点收敛为豆包单通道、后端删除可灵 / MiniMax 适配（见第二节说明）
- 文档同步（本文件 + README）

### 未完成 ❌

1. **DeepSeek 全链路真机实测** —— 账号登录 / chat / vision 均是代码层面完成，从未真实跑通，需要用户配合登录一次
2. ~~可灵 / MiniMax 官方 API 实测~~ —— **已按用户要求删除该功能**（无 key，用不到）
3. **清理测试数据** —— `data/` 里有测试画布、93+ 项测试文件、历史任务
4. **hub 端的独立 Web 界面（8000）仍在** —— 工作台设置页已代理大部分功能，但两套界面并存

---

## 七、启动 / 测试命令

```bat
:: 后端（venv 已就绪；会自动拉起豆包 hub）
cd /d E:\EliaTV-Infinite-Canvas
.venv\Scripts\python.exe -m backend.app
:: → http://127.0.0.1:8100

:: 豆包 hub（手动起，可选）
cd /d E:\doudoudoubao
start-hub.bat
:: → http://127.0.0.1:8000

:: 前端开发模式（可选）
cd /d E:\EliaTV-Infinite-Canvas\frontend
npm run dev   :: → http://localhost:5173（代理已配到 8100）

:: 前端构建（部署形态，改完前端必须重新 build）
npm run build
```

---

## 八、踩过的坑 / 经验

1. **FastAPI 的 `include_router` 不拍平路由**：判断路由是否注册要看 `/openapi.json` 或直接 curl，别数 `app.routes` 长度
2. **Git Bash 的 curl 发中文 JSON 会解析失败**（编码问题），测中文用浏览器或 ASCII
3. **杀 8100 服务器要按 PID**（`netstat -ano | grep 8100` → `taskkill //F //PID <pid>`），**绝不能 `taskkill //IM python.exe`** —— 会把用户的 hub（8000）一起杀掉
4. **Playwright chromium 已装在 `.venv`**；DeepSeek 登录用有头，对话用无头
5. **前端改动必须 `npm run build`**，后端按磁盘读 `frontend/dist`；改 Python 需重启进程
6. **【重要】`HKCU\Software\Microsoft\Command Processor\AutoRun` 会让所有 `.bat` / `.cmd` 双击时闪退** —— 该键原指向 fastfetch 美化脚本，脚本用 `if "%CMDCMDLINE:/c=%"=="%CMDCMDLINE%"` 判断，双击脚本时 `CMDCMDLINE` 含 `/c` 与引号，展开后**引号不配对 → 语法错误**。交互式 cmd（Win+R）无 `/c` 所以正常。**症状特征：`cmd /d /c "脚本"` 正常、双击闪退**。已用 `tools\cmd-autorun-fix.ps1` 清除（备份在 `tools\autorun_backup.txt`，可 `-Restore`）
7. **桌面上的 `start.bat` 副本会失效** —— 脚本用 `cd /d "%~dp0"` 定位 `.venv`，放到桌面就找不到。要放桌面请建**快捷方式**而不是复制文件

---

## 九、风险提示

- DeepSeek 网页端（PoW / 接口）与豆包网页端逆向**随时可能因官方改版失效**
- 视频通道已收敛为豆包 Seedance 单通道；若以后要用可灵 / MiniMax，需按 `tools/backup/video_providers.py.orig.bak` 与 git 历史恢复
- 豆包免费额度约 3 次 / 天 / 账号（不分时长），hub 有节流与风控隔离
- `data/` 含 DeepSeek 登录态，**勿外传**，也已加入 `.gitignore`

---

## 十、下一步行动清单（建议顺序）

1. 用户配合：DeepSeek 登录一次 → 实测 chat / vision 全链路
2. 清理测试数据（如需交付干净）
3. 可选：把 hub 的独立界面功能全部搬进工作台设置页，做到只需开一个窗口
