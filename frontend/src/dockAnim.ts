// AI 对话栏「从 Dock 图标弹出来 / 缩回 Dock 图标」的共用动画参数。
//
// Editor 里的气泡按钮 与 Sidebar 里的面板**必须用同一套时长和缓动** ——
// 两边各飞各的，看到的就是「面板自己缩小了，按钮才姗姗来迟」，而不是
// 「一个东西变成了另一个东西」。所以这里集中定义，两边都从这里取。
//
// 两个方向刻意做成不对称：
//   打开：按钮**先**飞走（快、干脆），面板随后从按钮的位置带一点回弹地弹出来。
//   收起：面板先缩回按钮的位置（此时按钮还藏着，免得两个东西同时在场），
//        等面板**快落地时**按钮才弹回来 —— ICON_CLOSE 的延迟 ≈ 面板的收缩时长。
//        这是「变回成按钮」而不是「关掉一个、出现另一个」的关键。

/** Dock 气泡按钮的边长（px）。Editor 用 h-11 w-11，Sidebar 用它换算起始缩放。
 *  2026-10-18：Dock 胶囊反复微调后定在「按钮 36 + 上下内边距 12 + 2 边框 = 50」，
 *  气泡按钮取同一个值才能和胶囊等高、底边对齐。 */
export const DOCK_ICON_SIZE = 50

/** 面板展开时长（ms） */
export const OPEN_MS = 420
/** 面板收起时长（ms）；按钮落回的延迟以它为基准 */
export const CLOSE_MS = 360

/** 面板展开 / 收起时的 transition（transform · opacity · visibility） */
export const PANEL_OPEN_TRANSITION =
  `transform ${OPEN_MS}ms cubic-bezier(.18,1.22,.34,1) 50ms, ` +
  'opacity 200ms ease-out 60ms, visibility 0s'

export const PANEL_CLOSE_TRANSITION =
  // 收缩过程保持不透明（看得到它一路缩进按钮），最后 0.2s 才淡出交棒给按钮
  `transform ${CLOSE_MS}ms cubic-bezier(.55,0,.78,.42), ` +
  `opacity 180ms ease-in 160ms, visibility 0s linear ${CLOSE_MS}ms`

/** Dock 气泡按钮起飞 / 落回的 transition */
export const ICON_OPEN_TRANSITION =
  'transform 200ms cubic-bezier(.4,0,1,.6), opacity 140ms ease-in'

export const ICON_CLOSE_TRANSITION =
  // 延迟 CLOSE_MS-100ms：面板还剩最后 100ms 时按钮开始回弹，正好接上
  `transform 300ms cubic-bezier(.2,1.5,.4,1) ${CLOSE_MS - 100}ms, ` +
  `opacity 160ms ease-out ${CLOSE_MS - 80}ms`
