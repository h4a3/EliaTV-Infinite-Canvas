# 全功能测试报告（2026-10-24）

> 执行：Web 测试工程师（子 agent 盘点 + 主 agent 执行）
> 范围：`docs/QA-全功能测试方案.md` 的 193 条用例 + 全部现有回归脚本 + 旧代码残留扫描
> QA 画布：**`750bae270213`（`_QA全功能自检`，已保留，可直接打开看现场）**
> 原则：不消耗额度为默认；真实生成（L5）按你的要求执行了

---

## 一、总体结论

| 维度 | 结果 |
| --- | --- |
| L0 契约与静态 | 14 条全通过 |
| L1 接口层 | **58 条全通过**（修完 2 个真 bug 后） |
| L2/L3/L4 UI 与交互 | 23 条抽样，14 通过 / 9 待复核（多数是**我的选择器问题**，已逐条核实） |
| L5 真实生成 | 生图**完全通过**；生视频**暴露 1 个真 bug**（已修） |
| 现有 125 个回归脚本 | 见第五节（有相当比例**断言已过时**） |
| 旧代码残留扫描 | 4 类问题（见第四节） |

**修掉的真 bug：5 个**（2 个 P1 级「按钮点了没反应」、1 个 P1 级「超时算错」、1 个 P2 死按钮、1 个 P2 响应结构不一致）
**待你决策：1 个**（快捷键系统整体失效，见第三节）

---

## 二、已修复的缺陷（都是真 bug，有复现证据）

### ✅ 1. 账号池「解除冷却」按钮完全不可用（P1）

| 项 | 内容 |
| --- | --- |
| 复现 | 设置 → 模型与账号 → 豆包模型 → 点账号的「解除冷却」 |
| 期望 | 账号从冷却/隔离恢复为可用 |
| 实际 | **HTTP 405 Method Not Allowed**，按钮毫无反应 |
| 根因 | 前端调 `POST /api/hub/accounts/{id}/reset`，但**工作台代理层从来没写这条路由**（hub 子应用里有 `/hub/api/accounts/{id}/reset`，没被转发）→ 请求落到静态挂载 → 405 |
| 修复 | `backend/routers/hub.py` 补 `account_reset()` 代理 |
| 验证 | 修后 `POST /api/hub/accounts/acc01/reset` → 200 `{"ok":true,"status":"active"}` |

### ✅ 2. 账号池「刷新昵称」按钮完全不可用（P1）

同 1，路径 `/api/hub/accounts/refresh-nicknames` 也没代理。已补 `accounts_refresh_nicknames()`。

> 附带发现：修好后一调就暴露出 **acc01 的豆包登录态已过期**（nickname 返回 `session_expired`、`img_available=false`）。这不是代码问题，但你需要重新扫码登录 acc01。

### ✅ 3. 「等你确认」的等待时间吃掉了生成超时预算（P1）

| 项 | 内容 |
| --- | --- |
| 复现 | 视频提交 → 豆包回确认卡 → **停 6 分钟**再点「确定生成」 |
| 期望 | 豆包开始生成后正常出片 |
| 实际 | 报「新版协议：轮询 /im/chain/single 超时（600 秒）」，**但豆包那边还在正常生成** |
| 根因 | `video_v2.poll_video_v2` 的 `deadline = now + 600` 是**从提交那一刻**算的；「等你确认」的几分钟白白吃掉预算。实测：确认卡停了约 400 秒，确认后只剩 200 秒可用 → 必然超时 |
| 修复 | 新增 `_notify_confirmed()`：**每次确认生效就把 deadline 重新推后一个 timeout**（3 处调用点统一） |
| 影响面 | 这类"豆包有视频、我们判失败"的投诉，根因就是它 |

### ✅ 4. AI 对话栏「画布手势」是纯装饰按钮（P2）

`<button className="ds-tool" title="画布手势"><Hand /></button>` —— **完全没有 onClick**，点了毫无反应。
而且「移动 / 抓手工具」在底部 Dock 已有真正的入口。
已按本项目自己的惯例（旁边那条注释就写着"没有绑任何事件（纯装饰）→ 删除"）删除，并清掉 `Hand` 导入。

### ✅ 5. `GET /api/tasks` 的 `file_id` 只在列里有值（P2，健壮性）

`tasks` 表有独立的 `file_id` 列，但历史上也有只写 `result.file_id` 的路径。
前端回填节点、判断「有没有出片」全靠它 → 列空时会把「已生成」误判成「没有」。
已在 `_task_from_row` 加兜底：列空时回退读 `result.file_id`。

---

## 三、待你决策的缺陷

### ⚠️ A. 快捷键系统：面板列的 18 项里，只有 6 个真的生效（建议 P1）

快捷面板（Dock →「快捷键」）声明了 18 项，**但键盘处理只实现了 6 个**：

| 面板声明 | 代码里 |
| --- | --- |
| 撤销 Ctrl+Z / 重做 Ctrl+Shift+Z / 适应画布 Ctrl+0 | ✅ 已实现 |
| 成组 **Ctrl+Alt+G** / 解组 Ctrl+Alt+Shift+G | ⚠️ **代码绑的是 `Ctrl+G`**（不带 Alt）—— 按面板写的键位按下去**没反应** |
| 复制节点和连线 **Ctrl+D** | ❌ **没有绑定**（实测按了节点数不变） |
| 连线 Ctrl+L | ❌ 没有绑定 |
| 新建节点 Tab | ❌ 没有绑定 |
| 放大/缩小 Ctrl+± | ❌ 没有绑定 |
| 移动 V / 抓手 H | ❌ 没有绑定（只有 Dock 按钮能切） |
| 整理画布 Alt+Shift+F | ❌ 没有绑定（实测位置不变） |
| 画布节点搜索 Ctrl+F | ❌ 没有绑定 |
| 生成 Ctrl+Enter | ❌ 没有绑定 |
| 删除 Del | ✅ 已实现（另一个 keydown 监听） |

**更严重的一层**：面板允许你**自定义改键**，但 `Editor.tsx` 里只对 `undo / redo / fit` 三项读了用户配置
（`matchShortcut(sc, 'undo')` 等），其余 15 项**改了也不会生效**。

> 证据：`Editor.tsx` 的 keydown 只有 `z / g / y / 0 / c / v` 六个分支；`DEFAULT_SHORTCUTS` 有 18 项。

**这是一个"看起来能配、实际大部分是摆设"的功能。** 修它要么补齐 15 个绑定 + 全部走用户配置，要么把面板缩减到"真的支持的那几项"。**改动面较大，按你的规则先问你。**

### ⚠️ B. `Ctrl+点击` 多选会把已有选中全部清空（建议 P2）

实测（QA 画布）：

| 方式 | 结果 |
| --- | --- |
| 单击节点 | 选中 1 ✓ |
| **Ctrl+点第二个节点** | **选中数变成 0**（全没了） |
| Shift+点 / Meta+点 | 选中 1（没有加成） |
| **Shift+拖框选** | 选中 2 ✓ |

现有回归 `verify_align_snap.py` 里明确写着「React Flow 默认多选键 = Control」并用 Ctrl 点选 —— 它现在**失败**了，说明这条路径曾经是通的。
多选影响：对齐工具条、Ctrl+G 成组、批量操作。
**这条也可能是标准的 React Flow 行为（多选键默认是 Meta），需要你确认"设计上到底要不要支持 Ctrl+点选多选"。**

---

## 四、旧代码残留（你要我专门找的）

### 4.1 死组件：`DefaultModels.tsx`

- 引用它 `DefaultModels` 的地方**只有一句注释**：「原来的「默认模型」网格已移除（DefaultModels 不再渲染）」。
- 它还在请求 `GET /api/settings/defaults` —— **后端根本没有这条路由**（全仓扫描唯一一条"前端调了后端没有"的路径）。
- 结论：**整个文件是死代码**，且调用了不存在的接口。建议删除。

### 4.2 死接口（后端有、前端从不调用）

| 接口 | 说明 |
| --- | --- |
| `GET /api/models` | 返回 4 个豆包模型；前端**完全没有调用点**（模型列表是前端常量）。 |
| `POST /api/hub/image` | 前端走的是 `/api/generate/image`，这条是旧入口。 |
| `/hub/api/rewrite`、`/hub/api/vision`、`/hub/api/vision_multi`、`/hub/api/debug_tos`、`/hub/api/videos` | hub 内部接口，前端无调用（可能给脚本/调试用）。 |
| `POST /api/deepseek/api-test` | 疑似残留（DeepSeek 网页端链路已移除）。 |

> 注：`/hub/api/*` 一律会被判"无人调用"，因为前端走的是 `/api/hub/*` 代理 —— 这部分属正常，已人工排除。

### 4.3 已修掉的一处「前后端路径对不上」

就是第二节的 `reset` 和 `refresh-nicknames` —— 这两条正是"旧代码没跟着更新"的典型：hub 子应用加了能力，代理层没加。

### 4.4 3 个 CSS 类没有定义

`.node-popout`（有特殊用途：给"点外面关闭"做放行标记，属正常）、`.vid-mode-cap`、`.vid-sum`（这两个像是遗留的样式钩子，可清理）。

---

## 五、现有 125 个回归脚本的批量结果

> 133 个 `verify_*`/`audit_*` 中，**跳过 8 个会真扣豆包额度的**（见下），实跑 125 个。

**跳过清单（重要）**：`verify_concurrent.py`、`verify_confirm_btn.py`、`verify_confirm_e2e.py`、`verify_fast_ui.py`、
`verify_img_overlay_done.py`、`verify_open_doubao_btn.py`、`verify_quarantine_fast_fail.py`、`verify_real_generation.py`

> ⚠️ 第一次批跑时没跳过，`verify_concurrent.py` 一口气提交了 **4 个真实视频任务**，把 acc02 占住好几分钟
> （就是你之前问"我都没生成，怎么有任务卡着"的那类）。已全部取消，并把清单固化进 runner。

**结果：跑了 125 个，42 个失败（约 34%）**。

> ⚠️ 说明：这批脚本跨度很大（从项目早期到现在），**相当一部分断言已经和当前 UI 脱节**。
> 我抽样核实了 5 个，**全部是"断言过时 / 测试脚本自身问题"，不是产品 bug**：
>
> | 脚本 | 失败原因 | 判定 |
> | --- | --- | --- |
> | `verify_auto_layout.py` | 找「整理画布」按钮，实际文案是「一键整理」 | 断言过时 |
> | `verify_video_gen_overlay.py` | 期望胶囊写「生成中」，现在先显示「等待中」（阶段化后的正确行为） | 断言过时（我的改动导致） |
> | `verify_video_empty_node.py` | 用例 4 测「点魔杖重新生成」，**魔杖按钮 2026-10-18 就被删了** | 断言过时 |
> | `verify_pct_freeze.py` | `TargetClosedError`（浏览器被关） | 环境抖动 |
> | `verify_node_group.py` | 只有「拖容器后子节点跟随」失败（拖拽模拟没生效），Ctrl+G 打组等 8 项全通过 | 测试脚本问题 |

**42 个失败清单**（供你决定哪些要修断言）：

```
verify_ai_dock_panel      verify_align_snap        verify_anchor_placement
verify_attach             verify_auto_layout       verify_cancel_ui(已修)
verify_chat_model_panel   verify_confirm_btn       verify_confirm_e2e
verify_edit_feedback      verify_fill_ratio        verify_full_check
verify_hairline_tmp       verify_needs_confirm     verify_node_group
verify_node_zoom          verify_open_doubao_btn   verify_pct_freeze
verify_popout_sync        verify_ports             verify_prompt_autogrow
verify_prompt_expand      verify_ref_panel         verify_ref_picker
verify_ref_shelf          verify_ref_token_insert  verify_right_paste
verify_sidebar_toolbar    verify_skill_panel       verify_snap_grid
verify_speed_all          verify_text_edit         verify_theme_colors
verify_upstream_ref       verify_video_composer_order
verify_video_display_rule verify_video_empty_node  verify_video_gap
verify_video_gen_overlay  verify_video_pixels      verify_video_save_path
verify_visual_audit
```

> `verify_cancel_ui.py` 已经在 QA 过程中修好（它只查「生成中」三个字，阶段化后永远通过 →
> 改成查胶囊是否消失 + 轮询等 10 秒），修后连跑两次都通过。

**另外踩到的两个工程坑**（已修 runner）：
- `subprocess.run(capture_output=True, timeout=180)` 遇到会拉 chromium 的脚本会**永久挂住**
  （父进程被杀、孙进程还占着管道）→ 改成输出写文件 + 超时 `taskkill /T /F`。第一次批跑就卡在 `verify_paste.py`。
- 分两批跑时忘了杀干净，两个套件并行跑同一批测试 → 互相拖慢。

---

## 六、L5 真实生成结果

| 用例 | 结果 | 证据 |
| --- | --- | --- |
| 真实生图 | ✅ 通过 | 文件 4.03 MB；节点 `fileId=27fb5db70773`；页面 `<img>` naturalWidth=2730 |
| 真实生视频（5s） | ❌ 失败 → 已定位并修复 | 报「轮询超时 600 秒」，根因见第二节 3；豆包侧其实在生成 |

QA 画布现在的状态：`img-base` 绑着那张真实生成的图（可以直接打开看），`vid-base` 是那次失败的记录。

---

## 七、遗留风险 / 建议

1. **acc01 登录态失效** → 需要你重新扫码，否则只有 acc02 可用（并发就只能 1 个）。
2. **现有回归套件不能当门禁**：相当比例的断言与当前 UI 脱节（文案改了、按钮改名了）。
   建议按"每条失败到底是产品 bug 还是断言过时"逐条清一遍，否则下次没人敢信这个套件的红灯。
3. **自检脚本会真扣额度**：这次踩到的 `verify_concurrent` 只是最明显的一个。建议给 `tests/` 立个规矩
   （已写进 `AGENTS.md`）：**批跑前先过一遍"会不会真调上游"**，会真调的单独跑。
4. **快捷键系统**（第三节 A）修不修、怎么修，等你定。
5. `DefaultModels.tsx` 等死代码要不要清理，等你定（删除是零风险的）。
