# 42 个失败脚本 · 逐条真实失败原因

_生成时间：2026-10-25 13:56　总耗时 9.8 分钟_

合计 41：❌失败 25　✅已通过 13　⏱超时 0　⏭跳过 3

| 脚本 | 结果 | 耗时 | 真实失败原因 |
| --- | --- | --- | --- |
| `verify_ai_dock_panel.py` | FAIL | 5.8s | 用例1b 气泡按钮与 Dock 分离: ✗ 找不到 Dock 胶囊 |
| `verify_align_snap.py` | FAIL | 9.1s | 用例0 左下角无网格吸附按钮: ✗ 还在 |
| `verify_anchor_placement.py` | PASS | 14.4s |  |
| `verify_attach.py` | PASS | 33.3s |  |
| `verify_auto_layout.py` | FAIL | 3.5s | AssertionError: 找不到「整理画布」按钮 |
| `verify_cancel_ui.py` | PASS | 14.9s |  |
| `verify_chat_model_panel.py` | FAIL | 5.9s | ② 底栏正方体入口: ✗ 没有 |
| `verify_confirm_btn.py` | SKIPPED | 0s |  |
| `verify_confirm_e2e.py` | SKIPPED | 0s |  |
| `verify_edit_feedback.py` | PASS | 24.1s |  |
| `verify_fill_ratio.py` | FAIL | 27.0s | playwright._impl._errors.TimeoutError: Page.wait_for_selector: Timeout 25000ms exceeded. |
| `verify_full_check.py` | PASS | 18.4s |  |
| `verify_hairline_tmp.py` | FAIL | 7.9s | TypeError: 'NoneType' object is not subscriptable |
| `verify_needs_confirm.py` | FAIL | 11.9s | ② 显示「等你确认」 → ✗ _tmp_nc |
| `verify_node_group.py` | PASS | 13.0s |  |
| `verify_node_zoom.py` | FAIL | 27.0s | playwright._impl._errors.TimeoutError: Page.wait_for_selector: Timeout 25000ms exceeded. |
| `verify_open_doubao_btn.py` | SKIPPED | 0s |  |
| `verify_pct_freeze.py` | FAIL | 6.4s | playwright._impl._errors.Error: Page.evaluate: TypeError: Cannot read properties of undefined (reading 'querySelectorAll') |
| `verify_popout_sync.py` | PASS | 33.1s |  |
| `verify_ports.py` | FAIL | 7.0s | hover_x = pb[0] + pb[2] / 2 |
| `verify_prompt_expand.py` | PASS | 21.3s |  |
| `verify_ref_panel.py` | PASS | 11.0s |  |
| `verify_ref_picker.py` | PASS | 19.9s |  |
| `verify_ref_shelf.py` | PASS | 22.1s |  |
| `verify_ref_token_insert.py` | FAIL | 12.2s | ⑦ 连线来的参考图缩略图仍在: 1 张 / 提示「」 ✗ 缩略图被误删 |
| `verify_right_paste.py` | FAIL | 17.4s | ① 粘贴后出现节点 → ✗ 0 |
| `verify_sidebar_toolbar.py` | FAIL | 41.4s | ✗ 输入框存在 |
| `verify_skill_panel.py` | PASS | 29.0s |  |
| `verify_snap_grid.py` | PASS | 12.0s |  |
| `verify_speed_all.py` | FAIL | 8.3s | ✗ 没拿到结果 |
| `verify_text_edit.py` | FAIL | 7.0s | playwright._impl._errors.Error: Page.evaluate: TypeError: Cannot read properties of null (reading 'getBoundingClientRect') |
| `verify_theme_colors.py` | FAIL | 27.1s | playwright._impl._errors.TimeoutError: Page.wait_for_selector: Timeout 25000ms exceeded. |
| `verify_upstream_ref.py` | FAIL | 36.6s | 上游图片自动变成参考图: ✗ 没有任何反应 |
| `verify_video_composer_order.py` | FAIL | 5.5s | ✗ composer-foot 没渲染（节点没选中？） |
| `verify_video_display_rule.py` | FAIL | 8.5s | ③ 点魔杖叫出输入框 → 底栏胶囊=[] ✗ 模型名文字丢了（用户要求恢复） |
| `verify_video_empty_node.py` | FAIL | 8.5s | 结果: 有失败 ❌ |
| `verify_video_gap.py` | FAIL | 7.4s | playwright._impl._errors.Error: Page.evaluate: TypeError: Cannot read properties of null (reading 'querySelector') |
| `verify_video_gen_overlay.py` | FAIL | 12.0s | ✗ 胶囊文字是「生成中 …」 — 等待中 |
| `verify_video_pixels.py` | FAIL | 7.9s | playwright._impl._errors.Error: Page.evaluate: TypeError: Cannot read properties of null (reading 'querySelector') |
| `verify_video_save_path.py` | FAIL | 0.5s | AttributeError: '_Resp' object has no attribute 'status_code' |
| `verify_visual_audit.py` | FAIL | 8.1s | TypeError: unsupported operand type(s) for -: 'str' and 'int' |
