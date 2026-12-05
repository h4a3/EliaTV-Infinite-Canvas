import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type ReactNode, useMemo } from 'react'
import {
  ReactFlow, Background, BackgroundVariant, MiniMap, SelectionMode, addEdge, useReactFlow,
  useEdgesState, useNodesState, useViewport, useStore, ConnectionMode,
  type Connection, type Node, type Edge, PanOnScrollMode,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import {
  AlignLeft, ArrowLeft, BoxSelect, Download, FileText, Film, FolderOpen, Image as ImageIcon, Map as MapIcon, Maximize2, Scissors, Volume2,
  MousePointer2, Music, Plus, Redo2, Save, ScrollText, Settings as SettingsIcon, MessageCircle, Star,
  PanelLeftClose, PanelLeftOpen, Trash2, Undo2, ChevronRight, Palette, Clapperboard, ScanEye, LayoutGrid, Upload, History, Search,
  AlignCenterHorizontal, AlignCenterVertical, AlignEndHorizontal, AlignEndVertical, AlignStartHorizontal, AlignStartVertical,
  AlignHorizontalSpaceAround, AlignVerticalSpaceAround, Wand2, Table2, Shapes, Sparkles, Box, Layers,
  Copy as CopyIcon, Play, Ungroup as UngroupIcon, Link2, Link2Off, Grid3x3,
  Smile, Hand, Keyboard, HelpCircle, BookOpen, History as HistoryIcon, X,
  ChevronDown, ChevronUp, Share2, PanelRight, Check, MoreHorizontal,
} from 'lucide-react'
import ZoomMenuPanel from '../components/ZoomMenuPanel'
import { useAnchoredPanelPos } from '../anchoredPanel'
import { useConfirm } from '../useConfirm'
import { createPortal } from 'react-dom'

/** BeefTV 的吸附格（use-canvas-selection-controller.ts 用的是 16px） */
const BEEF_GRID = 16
import { AddNodePanel, ADD_PANEL_W, type AddNodeSection } from '../components/AddNodePanel'
import { GRID_SIZE, alignCanvasNodes, layoutCanvasAuto, type AlignMode } from '../canvasLayout'
import {
  createNodeAlignmentContext, calculateNodeAlignment, snapCanvasOffsetToGrid, resolveNodeSize,
  type NodeAlignmentContext,
} from '../canvas/alignment'
import { api, fileRaw } from '../api'
import DesktopWindowBar from '../components/DesktopWindowBar'
import EliaLogo from '../components/EliaLogo'
import CanvasSidebar from '../components/CanvasSidebar'
import { ShortcutsDockPanel, RoleLibraryModal, HistoryPanel, GuideModal, loadShortcuts, matchShortcut, type ShortcutAction } from '../components/DockPanels'
import StyleLibrary from '../components/StyleLibrary'
import { NODE_MENU } from '../components/nodeMenu'
import { nodeTypes } from '../components/nodes'
import FileLibrary from '../components/FileLibrary'
import LogPanel from '../components/LogPanel'
import Sidebar from '../components/Sidebar'
import { useApp, resolveTheme } from '../store'
import { playFlow, startFlow, stopFlow, startFlowAll, stopFlowAll, unlockAllEdges, revalidateEdges, flowEdgeTypes, FLOW_CONFIG, FlowParticles, CUT_EDGE_EVENT } from '../components/FlowEdge'
import { genReset as genResetTasks } from '../genProgress'
import { DEFAULT_SIZE, currentViewRect, findFreeSpot, nodesBounds, placeAtAnchor } from '../placement'
import { DOCK_ICON_SIZE, ICON_CLOSE_TRANSITION, ICON_OPEN_TRANSITION } from '../dockAnim'

interface Props { canvasId: string }

/** 右键菜单宽度（px）。用户 2026-10-18 定为 210。
 *  ⚠️ 改这个值要同步菜单容器上的宽度任意值类 ——
 *     Tailwind 的动态类名编译期抽不出来，定位计算只能靠这个常量。 */
const MENU_W = 210

/** 对齐工具栏的 8 个按钮（顺序即网格排列顺序，与 Lucide 图标语义一一对应） */
const ALIGN_ITEMS: { mode: AlignMode; title: string; icon: ReactNode }[] = [
  { mode: 'left',         title: '左对齐',     icon: <AlignStartVertical size={15} /> },
  { mode: 'centerX',      title: '水平居中',   icon: <AlignCenterVertical size={15} /> },
  { mode: 'right',        title: '右对齐',     icon: <AlignEndVertical size={15} /> },
  { mode: 'top',          title: '顶对齐',     icon: <AlignStartHorizontal size={15} /> },
  { mode: 'centerY',      title: '垂直居中',   icon: <AlignCenterHorizontal size={15} /> },
  { mode: 'bottom',       title: '底对齐',     icon: <AlignEndHorizontal size={15} /> },
  { mode: 'distributeX',  title: '水平等距',   icon: <AlignHorizontalSpaceAround size={15} /> },
  { mode: 'distributeY',  title: '垂直等距',   icon: <AlignVerticalSpaceAround size={15} /> },
]

/** 单独抽出来订阅视口：只有这个百分比重渲染，不带着整个 Editor 一起刷 */
function ZoomBadge() {
  const { zoom } = useViewport()
  return <>{Math.round((zoom || 1) * 100)}%</>
}

function emptyData() {
  return { title: '', content: '', fileId: null, meta: {}, width: null, height: null }
}

/**
 * 「拉线松手后、还没选动作」阶段的**待定连线**：从上游节点的右锚点画一条虚线到松手点。
 *
 * 为什么需要（用户 2026-10-18 报「松手后线丢了」）：
 *   拖拽时那条线是 React Flow 画的**临时线**，松手就销毁了；而新节点要等用户
 *   在「＋」菜单里选了动作才建。这中间空窗几秒，画面上「线没了、节点也没有」，
 *   看起来就像拉线失败、白拉一趟。
 *
 * 画一条自己的虚线把这段空窗补上，语义也对：它指向「即将创建的新节点的位置」。
 * 用户点空白或选了动作 → connectMenu 置空 → 本组件随之卸载。
 */
function ConnectPendingLine({ fromNodeId, pointX, pointY, side = 'right' }:
  { fromNodeId: string; pointX: number; pointY: number; side?: 'left' | 'right' }) {
  // 订阅视口矩阵：平移/缩放画布时线要跟着重画
  const vp = useStore((st) => st.transform)
  const [pts, setPts] = useState<{ x1: number; y1: number; x2: number; y2: number } | null>(null)

  useLayoutEffect(() => {
    const calc = () => {
      /* ⚠️⚠️ 锚点必须取**实际起拖的那一侧**（用户 2026-10-21：
         「左侧拉线是从右侧出来的」）。
         原来这里写死 `.react-flow__handle-right` → 从左端口起拖时，
         线还是从节点右侧画出去，看着就像"从右边拉的"。 */
      const handle = document.querySelector(
        `.react-flow__node[data-id="${fromNodeId}"] .react-flow__handle-${side}`) as HTMLElement | null
      const rfEl = document.querySelector('.react-flow')
      if (!handle || !rfEl) { setPts(null); return }
      /* ⚠️ 坐标系必须统一（用户 2026-10-18 报「线没跟到鼠标/没跟到锚点」）：
           · `getBoundingClientRect()` 返回的是**视口**坐标；
           · `rf.flowToScreenPosition()` 返回的是**相对 .react-flow 容器**的坐标
             （容器顶部在 y=44，因为上面有一条任务栏）。
         本组件的 SVG 是 `absolute inset-0` 挂在同一个容器上，所以它的坐标系是**容器坐标**。
         → rect 那侧要减掉容器原点，否则线整体偏移一个顶栏高度。 */
      const origin = rfEl.getBoundingClientRect()
      const hb = handle.getBoundingClientRect()
      setPts({
        /* ⚠️ 起点要用 Handle **中心**，不是右边缘：Handle 有 12px 宽，
           用 hb.right 会让线起点落在锚点右侧 12px 处 → 看起来「线没连到节点上」
           （实测 startGap=[+5,0]）。终点实测 endGap=[0,0]，鼠标跟随是准的。 */
        x1: hb.left + hb.width / 2 - origin.left,
        y1: hb.top + hb.height / 2 - origin.top,
        x2: pointX,
        y2: pointY,
      })
    }
    calc()
    // 首帧量到的可能不准（节点刚渲染 / 缩放还在动），再补量两次
    const t1 = setTimeout(calc, 0)
    const t2 = setTimeout(calc, 120)
    window.addEventListener('resize', calc)
    return () => {
      clearTimeout(t1); clearTimeout(t2)
      window.removeEventListener('resize', calc)
    }
  }, [fromNodeId, pointX, pointY, vp, side])

  if (!pts) return null
  const dx = Math.max(36, Math.abs(pts.x2 - pts.x1) * 0.4)
  /* 曲线方向跟着锚点侧走：左侧起拖 → 往左鼓；右侧起拖 → 往右鼓 */
  const sgn = side === 'left' ? -1 : 1
  const d = `M ${pts.x1} ${pts.y1} C ${pts.x1 + sgn * dx} ${pts.y1}, ${pts.x2 - sgn * dx} ${pts.y2}, ${pts.x2} ${pts.y2}`
  /* 拖拽期间：底层一条淡白实线 + 上层一颗流动的光点。
     ⚠️ 之前按「两条线合在一起」把实线删了，只留粒子 → 粒子稀疏，整条线看起来是断的
     （用户 2026-10-18 报「拖拽出来的线还是蓝色、没对齐」，实测截图只剩一个小点）。
     正确做法与静止连线一致：**实线打底，粒子贴在上面跑**，两者同路径。 */
  return (
    <svg className="pointer-events-none absolute inset-0 z-[38] h-full w-full overflow-visible">
      {/* 底层实线：淡白，与静止连线同色同粗 */}
      <path d={d} fill="none" stroke={FLOW_CONFIG.lineColor}
            strokeWidth={FLOW_CONFIG.strokeWidth} />
      {/* ⚠️ 流光**必须**用和已建连线同一个组件（用户 2026-10-21
          「流动效果跟牵线效果不一致」）：以前这里另写了一份
          PendingFlowPath（3 颗 3px 粒子 / 3.2s），而静止连线是
          虚线 + 单颗渐变彗星 / 2.1s —— 拉着和松手后完全是两种动效。 */}
      <FlowParticles d={d} />
      <circle cx={pts.x2} cy={pts.y2} r={3.5} fill="var(--c-accent)" opacity={0.85} />
    </svg>
  )
}

/**
 * 把后端读回来的节点还原成 React Flow 能用的结构（2026-10-18）。
 *
 * 以前这里是 `setNodes(r.nodes)` 直接塞 —— 后端只存 type/position/data，
 * React Flow 靠 `parentId + style` 表达的编组关系整份丢掉，
 * 于是「打组后刷新自动解组」，而且子节点坐标是**相对容器**的，
 * 变回顶层后还会整体糊到组的左上角。
 *
 * 这里补三件事：
 *  1. 组的 parentId 由后端带回来，直接沿用；父节点已经不存在（删组残留）→ 当顶层；
 *  2. 组容器：把落库时借存在 data.width/height 的尺寸还原成 style，
 *     并补回 className（隐藏连线锚点）与 childCount / colorKey；
 *  3. **父节点必须排在子节点前面**（React Flow 的硬性要求，否则整组错位/报错）。
 */
function hydrateNodes(list: any[]): any[] {
  const byId = new Map(list.map((n) => [n.id, n]))
  // 1) 孤儿 parentId 归零，避免 React Flow 找不到父节点时直接抛错
  //    （后端返回的是 null，React Flow 只认 undefined）
  const fixed = list.map((n) => (n.parentId
    ? (byId.has(n.parentId) ? { ...n, parentId: n.parentId } : { ...n, parentId: undefined })
    : { ...n, parentId: undefined }))
  const byId2 = new Map(fixed.map((n) => [n.id, n]))
  // 2) 组容器外观 + 子节点计数
  const counts: Record<string, number> = {}
  // 老数据（本次修复前打的组）库里没有宽高：用子节点的相对坐标兜底量一个包围盒，
  // 否则容器会退化成 360×240。GROUP_PADDING 与 Editor 里打组时用的 28 保持一致。
  const childBounds: Record<string, { w: number; h: number }> = {}
  fixed.forEach((n) => {
    if (!n.parentId) return
    const w = Number(n.data?.width) || 320
    const h = Number(n.data?.height) || 320
    const b = childBounds[n.parentId] || { w: 0, h: 0 }
    childBounds[n.parentId] = {
      w: Math.max(b.w, (Number(n.position?.x) || 0) + w),
      h: Math.max(b.h, (Number(n.position?.y) || 0) + h),
    }
  })
  fixed.forEach((n) => { if (n.parentId) counts[n.parentId] = (counts[n.parentId] || 0) + 1 })
  const shaped = fixed.map((n) => (n.type === 'group'
    ? {
        ...n,
        style: {
          width: Number(n.data?.width) || (childBounds[n.id] ? childBounds[n.id].w + 56 : 360),
          height: Number(n.data?.height) || (childBounds[n.id] ? childBounds[n.id].h + 56 : 240),
        },
        className: 'canvas-group-node',
        data: { ...n.data, colorKey: n.data?.colorKey || 'gray', childCount: counts[n.id] || 0 },
      }
    : n))
  // 3) 父在前、子在后
  const out: any[] = []
  const seen = new Set<string>()
  const visit = (n: any) => {
    if (!n || seen.has(n.id)) return
    if (n.parentId) visit(byId2.get(n.parentId))
    seen.add(n.id)
    out.push(n)
  }
  shaped.forEach(visit)
  return out
}

/**
 * 让画布浮条（框选工具条 / 组工具条 / 多选工具条）**跟随画布缩放**。
 *
 * 背景（用户 2026-10-17）：「shift+左键创建分组功能条和打组功能条不跟缩放」。
 * 这些条挂在画布容器的**屏幕坐标系**里（不是 React Flow 的 viewport 里），
 * 所以平移/缩放时位置会更新、尺寸却永远是固定像素 —— 放大到 250% 时条只占节点一个角，
 * 缩到 37% 时又比整片节点还宽，看起来就是「没跟缩放」。
 *
 * 做法：每帧按 zoom 同时缩放**大小**和**位置**（直接写 DOM，不走 React state，
 * 与框选虚线框同一套思路，缩放过程中不掉帧）：
 *   · 视觉宽高 = 布局宽高 × zoom，用 `transform: scale(zoom)`，基点取左上角 `0 0`，
 *     这样写入的 left/top 就是**视觉左上角**，位置换算最直观；
 *   · 水平：居中于锚点，或左对齐锚点；
 *   · 垂直：默认浮在锚点上方（间距 gap 也乘 zoom，缩小时不会「贴在节点上」），
 *     上方空间不够就自动翻到下方。
 */
/** 上一次写进元素的位置签名 —— 值没变就不重复写（避免缩放层被反复重绘） */
const barStyleCache = new WeakMap<HTMLElement, string>()
function placeZoomBar(
  el: HTMLElement | null,
  anchor: { x: number; y: number; w: number; h: number },
  zoom: number,
  opts: { gap?: number; align?: 'center' | 'left'; vw?: number } = {},
) {
  if (!el) return
  const z = zoom > 0 ? zoom : 1
  /* 反向缩放（用户 2026-10-18）：
     「缩放越小功能条越大，缩放越大功能条越小」= 用 1/zoom 抵消画布缩放，
     即屏幕上大致保持原尺寸（相对画面看就是"缩小画布时条更大、放大时更小"）。

     ⚠️⚠️ **上限必须 1.25，对齐 LibTV**（用户 2026-10-22 给了 50% 缩放的对比图：
        「我们做的 50% 功能栏明显大一圈，确保缩放的倍率对齐 LibTV」）。
     实测依据（同一 DPI 1.33 的两张截图，除以 DPI 换成 CSS px 后对比）：
       · LibTV 50%：功能栏高 82 设备px → 61.6 CSS px ÷ 基准 49 = **1.26 倍**
       · 我们 50%：功能栏高 112 设备px → 84 CSS px ÷ 基准 49 = **1.70 倍**（撞到旧上限）
       → 我们比 LibTV 大 35%，正是用户看到的「大一圈」。
     更精确的横向校验（两张截图同为 1080 显示宽，功能栏占视口宽的比例）：
       · LibTV 50%：功能栏 830px / 1080 = **76.9%**
       · 我们旧版 50%（倍率 1.7）：1072 / 1080 = **99%（几乎占满）** ← 用户说的「大一圈」
       · 基准宽实测 696 CSS px → 要达到 76.9% 需 `1080×0.769/696 = **1.19**`
     ✅ 最终上限 **1.2**（≈1.19，取整好记）；下限 0.7 保留（放大时仍会略微收小）。 */
  const s = Math.min(1.2, Math.max(0.7, 1 / z))
  const gap = (opts.gap ?? 8) * s
  const w = el.offsetWidth || 0          // 布局宽（transform 不影响 offsetWidth）
  const h = el.offsetHeight || 0
  const vw = opts.vw || 9999
  const barW = w * s
  const barH = h * s
  const above = anchor.y - gap - barH >= 6
  const top = above ? anchor.y - gap - barH : anchor.y + anchor.h + gap
  let left = opts.align === 'left' ? anchor.x : anchor.x + anchor.w / 2 - barW / 2
  left = Math.max(8, Math.min(left, vw - barW - 8))
  /* 值没变就**不写**：浮条是缩放过的合成层，重复写样式会让浏览器反复重绘
     （典型症状就是「背景在闪、文字不闪」）。 */
  const next = `${Math.round(left)}|${Math.round(top)}|${s.toFixed(4)}`
  if (barStyleCache.get(el) === next) return
  barStyleCache.set(el, next)
  el.style.transformOrigin = '0 0'
  el.style.transform = `scale(${s.toFixed(4)})`
  el.style.left = `${Math.round(left)}px`
  el.style.top = `${Math.round(top)}px`
}


/** 弹层定位容器：按 `pos.side` 摆位 + 自动放尖角（用户 2026-10-22：dock 可放四边，
 *  弹层方向要跟着变 —— 底部 dock 向上弹、顶部 dock 向下弹、左侧向右、右侧向左）。 */
function PanelBox({ pos, className, style, children }: {
  pos: { left: number; bottom?: number; top?: number; right?: number
         tipX?: number; tipY?: number; side?: 'top' | 'bottom' | 'left' | 'right' } | null
  className?: string
  /** 额外样式（如快捷键面板的 --tip-x 变量） */
  style?: React.CSSProperties
  children: React.ReactNode
}) {
  const side = pos?.side ?? 'top'
  const posStyle: React.CSSProperties =
    side === 'top'
      ? { left: pos?.left ?? -9999, bottom: pos?.bottom ?? 0 }
      : side === 'bottom'
        ? { left: pos?.left ?? -9999, top: pos?.top ?? 0 }
        : side === 'right'
          ? { left: pos?.left ?? -9999, top: pos?.top ?? 0, transform: 'translateY(-50%)' }
          : { right: pos?.right ?? -9999, top: pos?.top ?? 0, transform: 'translateY(-50%)' }
  const tipStyle: React.CSSProperties =
    (side === 'top' || side === 'bottom')
      ? { left: pos?.tipX ?? '50%' }
      : { top: pos?.tipY ?? '50%' }
  return (
    <div className={`nodrag pointer-events-auto fixed z-[55] ${className || ''}`}
         style={{ ...style, ...posStyle }}>
      <span className={`panel-tip panel-tip-${side}`} style={tipStyle} />
      {children}
    </div>
  )
}

export default function Editor({ canvasId }: Props) {
  /* 删除节点前的确认弹窗（只有「节点里已有生成内容」时才弹，见 onDelete） */
  const askConfirm = useConfirm()
  const [projMenu, setProjMenu] = useState(false)   // 左上角项目菜单
  const tlCapRef = useRef<HTMLDivElement | null>(null)   // 主胶囊（点外面关闭时用它排除自身）
  /* 画布列表（③ 的下拉）—— **只显示当前工作区里的画布**
     （用户 2026-10-25：「不能读取全部项目，只能读取这个项目里面的画布」）*/
  const [cvMenu, setCvMenu] = useState(false)
  /* ③ 列表项右侧「⋯」点开的操作菜单（作用于哪张画布）*/
  const [cvActionFor, setCvActionFor] = useState<string>('')
  const cvActionRef = useRef<HTMLDivElement | null>(null)
  const [cvList, setCvList] = useState<{ id: string; name: string; workspace?: string; ws_flag?: number; created_at?: string }[]>([])
  /** 当前画布所属的工作区名（空 = 默认工作区，界面显示「未命名工作区」）*/
  const wsName = (cvList.find((c) => c.id === canvasId)?.workspace || '')
  /** 当前工作区里的画布（③ 的列表）
   *  ⚠️ **只收 ws_flag=1 的画布**（用户 2026-10-25：「不能读取到红框选的地方」）。
   *     · 工作区机制上线前就存在的旧画布（「画布 2026/10/25」「画布 9」之类）一律不列
   *     · 也不给「当前画布」开后门 —— 否则你在旧画布里时它照样会冒出来
   *       （这正是用户看到「画布 9」还挂着的原因）
   *     · 当前画布**本身属于工作区**时（flag=1）自然在列表里，✓ 照常落在它身上 */
  const wsCanvases = cvList
    /* ⚠️ **当前画布恒显示**（用户 2026-10-25 截图里③是「这个工作区里还没有画布」）：
       当前画布可能是老画布（ws_flag=0，没进过工作区体系），
       只按 ws_flag=1 过滤就会把「当前这张」也滤掉 → 列表空、✓ 也没处落。
       所以规则是：同工作区 且（属于工作区体系 或 就是当前画布）。
       别的老画布（既不同工作区、也不是当前）仍然不显示。 */
    .filter((c) => (c.workspace || '') === wsName && (c.ws_flag === 1 || c.id === canvasId))
    /* 按「画布 N」的序号排（画布 1、画布 2…），
       名字不是「画布 N」的排在后面按创建时间 */
    .sort((a, b) => {
      const na = Number((/^画布\s*(\d+)$/.exec(a.name.trim()) || [])[1] || 0)
      const nb = Number((/^画布\s*(\d+)$/.exec(b.name.trim()) || [])[1] || 0)
      if (na !== nb) return na - nb
      return a.created_at.localeCompare(b.created_at)
    })
  /* 就地改名（单击名字 → 输入框）*/
  const [nameDraft, setNameDraft] = useState('')
  const nameInputRef = useRef<HTMLInputElement>(null)
  /** 新建画布的默认名：画布 1 / 画布 2 …（用户 2026-10-25：「默认名字是画布1」）。
     *  - **工作区内**编号：每个新工作区的第一张画布都叫「画布 1」
     *  - 只认「画布 + 数字」这种命名，老的「画布 2026/10/25」不算进去
     *  - ③ 的「＋」传当前工作区的画布表；① 的「创建新项目」传空表（新工作区 → 画布 1）*/
  const nextCanvasName = (list: { id: string; name: string }[]) => {
    let max = 0
    for (const c of list) {
      const m = /^画布\s*(\d+)$/.exec((c.name || '').trim())
      if (m) max = Math.max(max, Number(m[1]))
    }
    return `画布 ${max + 1}`
  }

  /* 改的是哪个：'ws' = 工作区名（②），'cv' = 画布名（③）*/
  const [renaming, setRenaming] = useState(false)
  const [renameTarget, setRenameTarget] = useState<'ws' | 'cv'>('cv')
  /** 复制画布：把源画布的整张图（节点/连线）拷到一张新画布
   *  （用户 2026-10-25 的操作菜单里有「复制画布」）。节点 id 必须重新生成，
   *   否则两张画布的节点 id 撞车。 */
  const duplicateCanvas = async (src: { id: string; name: string }) => {
    try {
      const g = await api.get(`/api/canvases/${src.id}/graph`)
      const nc = await api.post('/api/canvases', {
        name: `${src.name} 副本`, ratio: '16:9',
        workspace: wsName, in_workspace: true,
      })
      if (!nc?.id) return
      const idMap = new Map<string, string>()
      const nodes = (g?.nodes || []).map((n: any) => {
        const nid = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`
        idMap.set(n.id, nid)
        return { ...n, id: nid, data: { ...(n.data || {}) } }
      })
      const edges = (g?.edges || []).map((e: any) => ({
        ...e,
        id: `xy-edge__${idMap.get(e.source)}-${idMap.get(e.target)}`,
        source: idMap.get(e.source),
        target: idMap.get(e.target),
      }))
      await api.put(`/api/canvases/${nc.id}/graph`, { nodes, edges, viewport: g?.viewport })
      setCvList((old) => [...old, { id: nc.id, name: nc.name, workspace: wsName, ws_flag: 1 }])
    } catch { /* 忽略 */ }
  }

  /** 改名保存：走 PATCH /api/canvases/{id}（后端有 CanvasPatch 接口）*/
  const commitRename = async () => {
    if (!renaming) return
    setRenaming(false)
    const v = nameDraft.trim()
    if (!v) return
    try {
      if (renameTarget === 'ws') {
        /* 工作区改名：把**当前画布**挪进新工作区（不动其它画布），
           这样 ③ 的列表自然只剩这个工作区里的画布。 */
        if (v === wsName) return
        await api.patch(`/api/canvases/${canvasId}`, { workspace: v, in_workspace: true })
        setCvList((old) => old.map((c) => (c.id === canvasId ? { ...c, workspace: v, ws_flag: 1 } : c)))
      } else {
        if (v === name) return
        await api.patch(`/api/canvases/${canvasId}`, { name: v })
        setName(v)
        setCvList((old) => old.map((c) => (c.id === canvasId ? { ...c, name: v } : c)))
      }
    } catch { /* 忽略 */ }
  }
  useEffect(() => {
    let alive = true
    api.get('/api/canvases')
      .then((r: any) => { if (alive) setCvList((r?.canvases || r?.items || []) as any) })
      .catch(() => { /* 忽略 */ })
    return () => { alive = false }
  }, [])
  /* ⚠️「⋯」操作菜单：点空白画布/别处要能关掉（用户 2026-10-25）。
     它是**嵌在胶囊内部**的（行里），所以上面那条「排除胶囊自身」的规则会把它一起放过
     → 这里单独挂一个监听：点在菜单里或 ⋯ 按钮上不管，其它地方一律关。 */
  useEffect(() => {
    if (!cvActionFor) return
    const close = (e: MouseEvent) => {
      const t = e.target as HTMLElement
      if (cvActionRef.current?.contains(t)) return
      if (t.closest?.('.tl-cv-more')) return
      setCvActionFor('')
    }
    window.addEventListener('mousedown', close)
    return () => window.removeEventListener('mousedown', close)
  }, [cvActionFor])

  /* ⚠️ 点外面关菜单时**必须排除胶囊自身**（用户 2026-10-25：「功能三展开后
     再次点击不能回收」）：
     事件顺序是 mousedown → click。若 mousedown 先把菜单关掉，紧接着的 click
     再执行 `setCvMenu(v => !v)`，此时 v 已经是 false → 又被打开，菜单收不回去。
     ✅ 所以胶囊内部的 mousedown 直接不管，交给各自的 onClick 切换。 */
  useEffect(() => {
    if (!projMenu && !cvMenu) return
    const close = (e: MouseEvent) => {
      const t = e.target as HTMLElement
      if (tlCapRef.current?.contains(t)) return
      setProjMenu(false); setCvMenu(false)
    }
    window.addEventListener('mousedown', close)
    return () => window.removeEventListener('mousedown', close)
  }, [projMenu, cvMenu])
  const [nodes, setNodes, onNodesChange] = useNodesState([])
  /** 双击聚焦时的目标缩放（用户 2026-10-22）：
   *  · 空节点 → 171%；有内容（图片/视频/正文）→ 200% */
  const FOCUS_ZOOM_EMPTY = 1.71
  const FOCUS_ZOOM_WITH_DATA = 2
  /* 节点列表的 ref 镜像：供 useMemo/useEffect 在不依赖 nodes 的情况下读最新值（见 nodesWithGrip 的说明） */
  const nodesRef = useRef<Node[]>([])
  /* ⚠️⚠️ **快捷键动作的「最新实现」引用**（用户 2026-10-25）。
     坑：keydown 的 useEffect 依赖数组里放不下 `groupSelection / doAutoLayout / ungroup …`
     （它们定义在这个 effect **后面**，写进依赖会 TDZ），于是 onKey 捕获的是
     **首次渲染**的闭包 —— 那时的 `nodes` 还是空数组
     → 按 Alt+Shift+F 会提示「没有可整理的节点」、Ctrl+Shift+G 找不到组。
     ✅ 每次渲染把最新实现挂到这个 ref 上，事件里只调 ref。 */
  const shortcutRef = useRef<(a: ShortcutAction) => void>(() => {})
  nodesRef.current = nodes

  /* 拖动时的对齐参考线（拖到与其他节点边缘/中线齐平时出现）。
     ⚠️ 它**只画线、不改位置** —— 用户 2026-10-17 明确「不要自研的对齐吸附，
     但这条线要留着」：吸附会把落点推离网格（最多半格 13px），
     而参考线只是视觉引导，不影响落点精度。 */
  /* 对齐参考线。`edge` = 命中的是节点的哪条边（0 左/上，1 中，2 右/下）——
     线必须画在**真正对齐的那条边**上，以前一律用左边，吸到右边缘时线就偏了。 */
  const [snapLines, setSnapLines] = useState<
    { orientation: 'v' | 'h'; pos: number; edge: 0 | 1 | 2 }[]
  >([])
  /* 本次拖动是否命中了参考线吸附（命中的话松手时**不要**再对网格取整，
     否则精确对齐会被 ±13px 的取整吃掉 —— 用户报「对齐总是差一点点」）。 */
  const snapActiveRef = useRef(false)
  /* ⚠️⚠️ **按轴记录参考线命中**（2026-10-25 修「抬手后不对齐」时加的）。
     以前只有一个 `snapActiveRef`（"任意一条轴命中了"）→ 拖动中就**整节点**都不取整，
     结果：没命中的那条自由轴也停在非网格位置（抬手后差最多半格 = 13px）。
     ✅ 拆成按轴：命中参考线的那条轴保持精确值，**另一条自由轴照常吸网格**。 */
  const snapHitXRef = useRef(false)
  const snapHitYRef = useRef(false)
  /** 本次拖动期间**是否真的做过网格取整**。
   *  松手时用它决定「还要不要再补一次网格修正」——
   *  以前不看这个标记，松手时又拿 (网格取整后的偏移 − 原始指针偏移) 减一次，
   *  等于把同一份误差**反了又放大**（实测落点最大偏 13px）。 */
  const gridRoundedRef = useRef(false)
  /** 拖动中最后一次命中的对齐目标（松手后 React Flow 会把位置取整到网格，
   *  那时重新找目标已经找不到 —— 必须沿用拖动过程中记下的这一条）。 */
  const snapTargetRef = useRef<{
    hitX: boolean; hitY: boolean; edgeX: 0 | 1 | 2; edgeY: 0 | 1 | 2
    lineX: number; lineY: number
  } | null>(null)
  const [edges, setEdges, onEdgesChange] = useEdgesState([])
  const [name, setName] = useState('')
  /* ⚠️ **浏览器标签页标题 = 画布名**（用户 2026-10-25：
     「进入这个画布内根据画布的备注同时修改 title」——
     这里的「备注」就是现有的**项目名** canvases.name，不新增字段）。
     动机：同时开多个画布时，标签页能分清哪个是哪个
     （以前永远是固定的「EliaTV · AI 无限画布工作台」）。
     ⚠️ 做成**独立 effect 依赖 name** 而不是写在加载回调里 ——
        这样以后画布内加了改名入口，标题会自动跟着变。 */
  /* ⚠️⚠️ 浏览器标签页标题 = **画布名 + 应用名**（用户 2026-10-25：
     「修改 title，指的是修改浏览器标签页标题文案，根据画面 name 来确定」）。
     · 有画布名 → `画布名 · EliaTV`（带应用名，多开几个标签也能认出是哪个应用）
     · 没有画布名 → 默认全称
     以前只写 `name`，标签页上光秃秃一个画布名，分不清是什么应用。 */
  const APP_TITLE = 'EliaTV · AI 无限画布工作台'
  /* 标签页标题排版（用户 2026-11-07）：
     **项目名 - 画布名 - EliaTV - AI无限画布**
     比原来只挂工作区名更完整：多标签页并排时能一眼看出
     「哪个项目 / 哪张画布 / 什么应用」。
     ⚠️ 用「 - 」而不是「·」—— 用户给的就是连字符排版；
        两侧留空格是因为中文与英文混排时紧贴着读起来会糊在一起。 */
  useEffect(() => {
    document.title = [
      wsName || '未命名工作区',
      name || '画布 1',
      'EliaTV',
      'AI无限画布',
    ].join(' - ')
  }, [wsName, name])
  /* ⚠️ 离开画布（组件卸载）要把标题还原成首页的 —— 否则返回列表页后
     标签页还挂着上一张画布的名字（实测会出现，用户看着像改名没生效）。 */
  useEffect(() => () => { document.title = APP_TITLE }, [])
  const [loaded, setLoaded] = useState(false)
  /* 入场动画只给「这次真正新建」的节点播（用户 2026-11-12：
     「创建完后在默认正常状态下不需要有过度动画，现在的效果是有的」）。
     `null` = 还没建立基线；`loaded` 一到位就把当前这批 id 当基线存下 ——
     它们是"打开画布时加载的"，不该动。之后 diff 出的新 id 才播。 */
  const seenNodeIdsRef = useRef<Set<string> | null>(null)
  useEffect(() => {
    if (!loaded) return
    const ids = new Set(nodes.map((n) => n.id))
    if (seenNodeIdsRef.current === null) { seenNodeIdsRef.current = ids; return }
    const prev = seenNodeIdsRef.current
    const fresh = [...ids].filter((id) => !prev.has(id))
    seenNodeIdsRef.current = ids
    if (fresh.length === 0) return
    /* 等这一帧把新节点挂进 DOM 再打标记（否则 querySelector 找不到）。
       动画结束立刻移除类：留着的话 DOM 一旦重建会又播一次。 */
    requestAnimationFrame(() => {
      for (const id of fresh) {
        const el = document.querySelector(
          `.react-flow__node[data-id="${id}"] > .canvas-node`)
        if (!el) continue
        el.classList.add('node-enter')
        const done = () => {
          el.classList.remove('node-enter')
          el.removeEventListener('animationend', done)
        }
        el.addEventListener('animationend', done)
      }
    })
  }, [nodes, loaded])
  // flush（离开画布时的强制落盘）要用**最新**的 loaded，闭包里的会过期
  const loadedRef = useRef(false)
  useEffect(() => { loadedRef.current = loaded }, [loaded])
  const [menu, setMenu] = useState<{ x: number; y: number; flowX: number; flowY: number } | null>(null)
  const [menuView, setMenuView] = useState<'root' | 'add'>('root')
  const [nodeSearch, setNodeSearch] = useState('')
  const [searchOpen, setSearchOpen] = useState(false)   // 标题栏搜索图标展开态   // 「添加节点」面板的搜索词
  const uploadInputRef = useRef<HTMLInputElement>(null)
  const uploadPosRef = useRef({ x: 0, y: 0 })
  const [connectMenu, setConnectMenu] = useState<{
    x: number; y: number; flowX: number; flowY: number;
    /** 待定虚线用的**容器坐标**松手点（与 x/y 同系，供 ConnectPendingLine 画线）。
     *  ⚠️ 不能只靠 flowX/flowY 反推：`screenToFlowPosition` 吃视口坐标、返回容器坐标，
     *     再 `flowToScreenPosition` 转回来会差一个容器偏移（实测上下偏 54px）。 */
    pointX: number; pointY: number;
    fromNodeId: string; fromHandleId: string | null;
    /** 从哪一侧起拖（左右端口）—— 待定连线要从同侧画出来 */
    side: 'left' | 'right';
    /** 拖拽时那条临时流光的 id，松手建节点后新边复用它 */
    pendingEdgeId?: string | null;
    /* ⚠️ 这里**不再有 ghostId**：以前「拉线松手」会造一个隐形临时节点 + 一条临时边，
       让菜单打开期间那条线看起来还连着。代价是它会残留在画布数据里
       （实测堆积过 16 个 invisible 节点 + 21 条边，还把「一键整理」的排布搅乱）。
       用户 2026-10-17 要求：整个临时节点机制删掉。 */
    /** plus = 松手处的蓝色「＋」按钮（对齐 LibTV）；menu = 点＋后展开的下游动作菜单 */
    stage: 'plus' | 'menu';
    /* ⚠️ 从**框选组 ⊕** 拉线时带上全部成员 id（用户 2026-10-22：
       「拉动框选框的⊕，相当于一次性拉框选框内的全部节点并新建一个节点」）。
       有这个字段 = 建节点后要为**每个成员**各建一条边。 */
    groupMemberIds?: string[];
    /** 框选组拉线是从哪一侧起拖的（决定新节点是上游还是下游） */
    groupSide?: 'left' | 'right';
  } | null>(null)
  // 框选后弹出的功能菜单（由「拖拽柄小点」拖出来，不再自动弹出）
  const [shiftMenu, setShiftMenu] = useState<{
    x: number; y: number; anchor: { x: number; y: number }; nodeIds: string[]
  } | null>(null)
  // 框选得到的一组节点：会被显示成「一个大节点」（虚线包围框 + 顶标签）
  const [selGroup, setSelGroup] = useState<string[] | null>(null)
  // 上面那个包围框的屏幕矩形（相对画布容器）
  const [groupBox, setGroupBox] = useState<{ x: number; y: number; w: number; h: number } | null>(null)


  // 「普通多选」（Ctrl/⌘ 逐个点选，不走框选分组）的包围盒。有值时在选区上方浮出对齐工具条。
  // 与 groupBox 分开：框选分组有自己的「大节点」外观（虚线框 + 拖拽柄 + 功能菜单），
  // 两者同时出现会互相压住，所以互斥渲染。
  const [pickBox, setPickBox] = useState<{ x: number; y: number; w: number; h: number } | null>(null)
  // 拖拽柄（小点）拖动中的位置（相对画布容器）；非空表示正在拖
  const [stemDrag, setStemDrag] = useState<{ x: number; y: number } | null>(null)
  const stemDraggingRef = useRef(false)
  const [viewportTick, setViewportTick] = useState(0)   // 平移/缩放结束后触发包围框重算
  /* 视口/节点是否**正在**变化（平移、缩放、拖节点）。
     ⚠️ 浮条（框选工具条 / 组工具条 / 多选工具条）的位置以前是**每帧**测量 + 写 DOM，
     静止时也照跑。缩放到 0.6 倍后浮条是 `transform: scale()` 的元素，浏览器合成层
     被每帧强制重绘 → 用户实测「鼠标靠近胶囊就闪，文字还在、背景在闪」。
     现在只有真的在动（onMoveStart / onNodeDragStart）时才跑 rAF，静止时完全不测量。
     ⚠️ 拖节点也必须算「在动」：React Flow 拖拽是**直接改 DOM transform**、
     不走 React 提交，只靠渲染补写会差一帧（用户报「拖动时轻微跟不上」）。 */
  const [viewMoving, setViewMoving] = useState(false)
  /* 「正在拖动画布 / 拖节点」→ 给 .react-flow 打 `canvas-interacting`。
     LibTV 用这个 class 隐藏并暂停连线粒子（`.canvas-interacting .flow { visibility:hidden }`），
     我们之前写了这条 CSS 却**从来没打上这个 class**，等于一直是死的（用户报「拖动时粒子还在跑」）。
     ⚠️ 用 MutationObserver 直接盯 React Flow 自己打在 pane 上的 `dragging` class：
        它是拖拽的**同一帧**就加/删的，比 setState → 渲染快一个 commit，
        粒子不会「粘」在旧位置上。 */
  useEffect(() => {
    const root = document.querySelector('.react-flow')
    const pane = root?.querySelector('.react-flow__pane')
    if (!root || !pane) return
    const sync = () => root.classList.toggle('canvas-interacting', pane.classList.contains('dragging'))
    sync()
    const mo = new MutationObserver(sync)
    mo.observe(pane, { attributes: true, attributeFilter: ['class'] })
    /* ⚠️⚠️ 兜底：`canvas-interacting` 会把**所有连线粒子** `visibility:hidden`。
       它由「拖拽开始/结束」成对增删，但拖拽被中断时（鼠标松开在窗口外、
       切走标签页、按 Esc、指针被别的层接管）`onNodeDragStop` 可能不触发，
       class 就**永久**留在 .react-flow 上 ——
       表现是：连线本身还在、悬停/点击仍有反应（白色锁定微光），
       但**粒子彻底不出现**，用户只会说「线不流动了」（2026-10-21 用户报障）。
       这里在每次松手 / 窗口重新聚焦 / 页面可见时补一刀：只要 pane 不在拖拽
       状态，就保证这个 class 被摘掉。 */
    const heal = () => {
      if (!pane.classList.contains('dragging')) root.classList.remove('canvas-interacting')
    }
    window.addEventListener('pointerup', heal, true)
    window.addEventListener('pointercancel', heal, true)
    window.addEventListener('blur', heal)
    document.addEventListener('visibilitychange', heal)
    return () => {
      mo.disconnect()
      root.classList.remove('canvas-interacting')
      window.removeEventListener('pointerup', heal, true)
      window.removeEventListener('pointercancel', heal, true)
      window.removeEventListener('blur', heal)
      document.removeEventListener('visibilitychange', heal)
    }
  }, [])
  const [minimapOpen, setMinimapOpen] = useState(false) // 小地图默认隐藏，点 Dock 按钮从下往上滑出
  /* 缩放菜单（用户 2026-10-18，LibTV 参考图）：点左下角缩放数字展开。
     之前那里是个**纯展示的徽标**（ZoomBadge 只读 viewport），点了没反应。 */
  const [zoomMenuOpen, setZoomMenuOpen] = useState(false)
  const zoomBadgeRef = useRef<HTMLSpanElement | null>(null)
  /** 网格吸附：节点拖动时对齐到网格。默认开（与 React Flow 的 snapToGrid 默认值一致）。 */
  /** 正在拖动的是不是**组**（组拖动时不吸附网格，见下方 snapToGrid 注释） */
  const [draggingGroup, setDraggingGroup] = useState(false)
  /* ⚠️⚠️ **拖动期间临时关闭「只渲染视口内元素」**（用户 2026-10-22：
     「拖移到当前显示的画布外显示就会出现问题」—— 组一移出视口就被 RF 卸载，
     **拖动会话直接断掉** → 松手时位置冻结在最后一帧 → 看着像「跳回原来的位置」。
     React Flow v12 的 onlyRenderVisibleElements **默认 true**，就是元凶。
     ✅ 只在拖动时关掉（拖动中节点本来就在视口内、能抓到，不存在裁剪问题），
        松手后再恢复 —— 平时大画布的性能不受影响。 */
  const [dragInProgress, setDragInProgress] = useState(false)

  /* ⚠️ **dock 栏位置**（用户 2026-10-22：设置里可调 dock 位置，支持左/右/下/上）。 */
  const [dockPos, setDockPos] = useState<'bottom' | 'top' | 'left' | 'right'>(() => {
    try {
      const v = localStorage.getItem('cv.dockPos')
      return (v === 'top' || v === 'left' || v === 'right') ? v : 'bottom'
    } catch { return 'bottom' }
  })
  useEffect(() => {
    try { localStorage.setItem('cv.dockPos', dockPos) } catch { /* 忽略 */ }
    /* ⚠️ dock 位置变了 → **清掉 AI 对话面板的位置持久化**（用户 2026-10-22）：
       面板位置是用户拖出来的、会存在 localStorage；dock 换了边之后那个旧坐标
       可能正好压在 dock 上（实测 dock 在右时面板跑到右边、被 dock 盖住 → 「ai对话框丢失了」）。
       ✅ 清掉后，下次打开面板会按**当前 dock 位置**重新算一个不冲突的落点。 */
    try { localStorage.removeItem('ds-panel-pos') } catch { /* 忽略 */ }
  }, [dockPos])
  /* 设置面板改位置 → 通过自定义事件同步过来（设置面板是独立组件，拿不到这里的 state） */
  useEffect(() => {
    const h = (e: Event) => {
      const v = (e as CustomEvent).detail
      if (v === 'top' || v === 'left' || v === 'right' || v === 'bottom') setDockPos(v)
    }
    window.addEventListener('dock-pos:set', h)
    return () => window.removeEventListener('dock-pos:set', h)
  }, [])

  const [snapToGrid, setSnapToGrid] = useState<boolean>(() => {
    try { return localStorage.getItem('cv.snapToGrid') !== '0' } catch { return true }
  })
  /* ⚠️⚠️ **拖动期间**才把网格吸附交给 React Flow（用户 2026-10-21「网格吸附的效果丢失了」）。
     背景：为了修「对齐差一点」，我曾把 `snapToGrid={false}` 全程关掉、
     改由 finalizeDragDrop 在**松手时**吸一次网格 —— 结果松手后是吸附的，
     但**拖动过程中节点跟着鼠标走小数位置**（实测 544.37），
     完全没有「咔哒吸住」的手感，用户就认为网格吸附丢了。
     （RF 的 snapToGrid 在拖动的**每一帧**都会取整，见 @xyflow/system XYDrag。）
     ✅ 现在两段分工：
        · 拖动中：snapToGrid = 拖动中且开关开着 → 实时吸附（恢复手感）；
        · 松手后：立刻置false → 避免 RF 再取整一次、把刚对齐到0px 的边推走；
          最终落位仍由 finalizeDragDrop 精确处理（命中参考线的轴不吸网格）。*/
  const [dragging, setDragging] = useState(false)
  const snapWhileDragging = snapToGrid && dragging

  /* ⚠️ `dragging` 状态的**兜底复位**（网格吸附依赖它，见下方 snapWhileDragging）。
     和上面那个 canvas-interacting 同理：`onNodeDragStop` 在拖拽被中断时
     （鼠标松开在窗口外、切标签页、按 Esc）可能不触发 →
     `dragging` 永远为 true → **之后每次单点拖动都会被 RF 再次取整**，
     表现为「网格吸附怎么又变回差一点的老样子」。这里补一刀。 */
  useEffect(() => {
    const heal = () => {
      const pane = document.querySelector('.react-flow__pane')
      if (pane && !pane.classList.contains('dragging')) setDragging(false)
    }
    window.addEventListener('pointerup', heal, true)
    window.addEventListener('pointercancel', heal, true)
    window.addEventListener('blur', heal)
    document.addEventListener('visibilitychange', heal)
    return () => {
      window.removeEventListener('pointerup', heal, true)
      window.removeEventListener('pointercancel', heal, true)
      window.removeEventListener('blur', heal)
      document.removeEventListener('visibilitychange', heal)
    }
  }, [])
  /* 节点连线的显示开关（用户 2026-10-18）：默认**开启**，点一下隐起来，再点恢复。
     ⚠️ 持久化到 localStorage 是个**双刃剑**：好处是关掉不会被刷新重置；
        坏处是关过一次之后就**每次打开画布都是关的**，用户会以为「连线丢了」
        （这正是用户 2026-10-18 报的）。所以补两条：
          ① 用独立前缀的 key，将来要改行为只要换 key 即可，不用清理用户浏览器；
          ② 关着进入画布时**弹一次提示**，直接告诉用户是开关关着、点哪能打开。 */
  const [edgesVisible, setEdgesVisible] = useState<boolean>(() => {
    try { return localStorage.getItem('cv.edgesVisible') !== '0' } catch { return true }
  })
  const edgesHiddenHintShown = useRef(false)
  useEffect(() => {
    try { localStorage.setItem('cv.edgesVisible', edgesVisible ? '1' : '0') } catch { /* 忽略 */ }
  }, [edgesVisible])
  useEffect(() => {
    if (edgesVisible || edgesHiddenHintShown.current) return
    edgesHiddenHintShown.current = true
    setToast('节点连线当前是隐藏状态 · 点左下角的连线按钮可恢复')
    const t = setTimeout(() => setToast(''), 6000)
    return () => clearTimeout(t)
  }, [edgesVisible])
  /* 只切换一个 class：连线数据不动，纯视觉隐藏（`.edges-hidden` 在 index.css 里定义） */
  useEffect(() => {
    wrapper.current?.classList.toggle('edges-hidden', !edgesVisible)
  }, [edgesVisible])
  /* ⚠️ `onConnectStart` 是否**真正**触发过。
     `connectingRef` 是"按下端口就开闸"的粗判据，它在「抓端口拖动节点」时也会是 true；
     只有本 ref 能区分「真的在连线」与「只是拖节点」。
     倾斜必须两者都为 true，否则拖节点的第一帧会闪一下倾斜。 */
  const connStartedRef = useRef(false)

  /* ⚠️ **在端口上按下就提前开闸**（用户 2026-10-20：「3D 倾斜触发不够敏感」）。
     React Flow 自己要等指针移动几像素才触发 `onConnectStart`，
     实测前 2 帧 transform 是空的（= 按下后有一小段"完全没反应"）。
     ✅ 这里用捕获阶段监听 mousedown：命中 `.react-flow__handle` 就把
        `connectingRef` 置 true，倾斜立刻有反馈。
        置 false 仍由 onConnectEnd / 全局 mouseup 负责。 */
  useEffect(() => {
    const host = wrapper.current
    if (!host) return
    const onDown = (e: MouseEvent) => {
      const t = e.target as HTMLElement | null
      if (t?.closest?.('.react-flow__handle')) connectingRef.current = true
    }
    host.addEventListener('mousedown', onDown, true)
    return () => host.removeEventListener('mousedown', onDown, true)
  }, [])

  /* ⚠️⚠️ 节点的「悬停 3D 倾斜」（用户 2026-10-20）：
     鼠标在节点上移动时，卡片按光标位置做一点点 rotateX/rotateY ——
     光标在右下 → 右下角"压下去"，像卡片被手指按着，有立体感。

     ⚠️ 几个必须注意的点：
     1) 倾斜加在 **`.node-body`** 上：
        · 不能加 `.react-flow__node`（外层 transform 由 React Flow 管着 translate）
        · 也不能加 `.canvas-node` —— 它含 `.node-composer`（对话框）和
          `.img-toolbar`（功能条），那样这两块会跟着歪。
          `.node-body` 的兄弟才是它们 → 只让卡片本体倾斜。
     2) 用**事件委托**挂在画布容器上，不给每个节点单独绑监听
        （节点几十个、还会反复重挂载，逐个绑会漏、也会泄漏）。
     3) **拖动中 / 编辑态不做倾斜**：拖动时 React Flow 在改位置，
        再加个 transform 会让人看着"飘"；编辑态是全屏浮层，倾斜很怪。
     4) 离开时用较长的 transition 回正（.28s），移动中只用 .08s，
        否则移动时会有"黏滞感"。 */
  useEffect(() => {
    const host = wrapper.current
    if (!host) return
    const MAX_DEG = 22
    let cur: HTMLElement | null = null

    /* 同时可能被倾斜的节点（源 + 光标下的），复位时要一起清 */
    const tilted = new Set<HTMLElement>()

    const restore = (el: HTMLElement | null) => {
      if (!el) return
      el.style.transition = 'transform .28s cubic-bezier(.22,.61,.36,1), box-shadow .28s ease'
      el.style.transform = ''
      el.style.boxShadow = ''
      el.style.transformStyle = ''
      /* 子元素的反向旋转必须一起清，否则对话框会停在歪掉的角度 */
      el.querySelectorAll<HTMLElement>('.node-composer, .img-toolbar').forEach((ch) => {
        ch.style.transform = ''
        ch.style.transformOrigin = ''
        ch.style.transition = ''
      })
    }
    const restoreAll = () => { tilted.forEach(restore); tilted.clear() }

    /** 给一个卡片节点施加倾斜（并给对话框/功能条加反向旋转） */
    const tiltOne = (target: HTMLElement, mx: number, my: number) => {
      const r = target.getBoundingClientRect()
      if (!r.width || !r.height) return
      const px = (mx - r.left) / r.width - 0.5
      const py = (my - r.top) / r.height - 0.5
      /* ⚠️ 灵敏度：角度曲线取 sign(x)*|x|^0.7 —— 线性映射时鼠标偏一点点
         只有 1~2°，看着像没反应；取幂后小偏移也有明显角度。 */
      const boost = (v: number) => Math.sign(v) * Math.pow(Math.abs(v), 0.7)
      const ax = -boost(py) * MAX_DEG
      const ay = boost(px) * MAX_DEG
      target.style.transition = 'transform .05s linear'
      target.style.transform =
        `perspective(600px) rotateX(${ax.toFixed(2)}deg) rotateY(${ay.toFixed(2)}deg) scale(1.035)`
      target.style.transformStyle = 'preserve-3d'
      target.style.boxShadow = '0 26px 56px rgba(0, 0, 0, .55)'
      /* 对话框 / 功能条：反向旋转 + 共用同一旋转中心 → 视觉上保持水平 */
      const rcx = r.left + r.width / 2
      const rcy = r.top + r.height / 2
      target.querySelectorAll<HTMLElement>('.node-composer, .img-toolbar').forEach((ch) => {
        const cr = ch.getBoundingClientRect()
        ch.style.transformOrigin = `${(rcx - cr.left).toFixed(1)}px ${(rcy - cr.top).toFixed(1)}px`
        ch.style.transition = 'transform .05s linear'
        ch.style.transform = `rotateY(${(-ay).toFixed(2)}deg) rotateX(${(-ax).toFixed(2)}deg)`
      })
      tilted.add(target)
    }

    const onMove = (e: MouseEvent) => {
      /* ⚠️ 触发规则（用户 2026-10-20 两次修正）：
         ① 「拉线连接时」倾斜 —— 保留（早先定的）。
         ② 「鼠标靠近**有连线的节点**」也倾斜（"鼠标靠近连接的节点就会出现 3D 倾斜"）。
            没有连线的节点靠近时不歪，避免满屏卡片乱动。
         ③ 拖动节点时一律不倾斜。
         → 这里**不能**一上来就 return，得先算出命中谁、它有没有连线。 */
      const connecting = connectingRef.current && connStartedRef.current

      /* ⚠️⚠️ 区分「拖节点」和「拉连线」（用户 2026-10-20：「拖动节点刚开始拖动的时候会抖动」）。
         提前开闸那步在 **mousedown 命中 `.react-flow__handle`** 时置 true；
         但用户**抓着端口拖动节点**（不连线）时，onConnectStart 根本不会触发，
         闸门却一直开着 → 倾斜一直生效 + 节点自己在移动 → 抖。
         ✅ 判据：React Flow 真正在连线时会加 `.connectingfrom` / `.connectingto`；
            若节点带 `.dragging` 而没有这两个类 → 这是**拖节点**，立刻关闸 + 复位。 */
      const rfDrag = (e.target as HTMLElement | null)?.closest?.('.react-flow__node') as HTMLElement | null
      const connActive = !!host.querySelector(
        '.react-flow__handle.connectingfrom, .react-flow__handle.connectingto')
      if (rfDrag?.classList.contains('dragging') && !connActive) {
        connectingRef.current = false
        restoreAll()
        return
      }

      /* ⚠️⚠️⚠️ 命中判断**改用流坐标 + 节点未变换的盒子**（不再用 DOM 命中）。
         原因：倾斜**本身就会移动卡片**，而 DOM 命中（e.target / elementFromPoint）
         看到的是**倾斜后的**结果 →
           倾斜 → 卡片挪开 → 光标下不再是卡片 → 判定没命中 → 复位 → 卡片回来 → 又倾斜 …
         这就是用户说的「总会出现恢复成平面，倾斜丢失又恢复，以此循环」。
         ✅ 改成：光标 → 流坐标 → 与各节点**未变换**的盒子比对。
            盒子来自 rf.getNodes() 的 position + measured（React Flow 量出来的原始尺寸），
            **完全不受我们的 transform 影响** → 命中判定稳定，振荡彻底消失。 */
      const fp = rf.screenToFlowPosition({ x: e.clientX, y: e.clientY })
      const NEAR = 40   // 盒外 40px 也算"靠近"
      let hitId: string | null = null
      let hitDist = Infinity
      /* ⚠️⚠️ **组内子节点的 position 是「相对父组」的**（React Flow 的约定）——
         直接拿来算盒子会算到画布左上角 → 永远命不中 → 组里的节点靠近也不倾斜
         （用户 2026-10-20：「默认状态下不会触发倾斜」，实测就是组内节点不触发）。
         ✅ 沿 parentId 链把父组的 position 累加起来，得到**绝对位置**。 */
      const nodeById = new Map(rf.getNodes().map((n) => [n.id, n]))
      const absPos = (n: any) => {
        let x = n.position.x, y = n.position.y
        let p = n.parentId ? nodeById.get(n.parentId) : undefined
        let guard = 0
        while (p && guard++ < 10) {
          x += p.position.x
          y += p.position.y
          p = p.parentId ? nodeById.get(p.parentId) : undefined
        }
        return { x, y }
      }
      for (const n of rf.getNodes()) {
        if (n.type === 'group') continue
        const w = (n as any).measured?.width ?? (n as any).data?.width ?? 300
        const h = (n as any).measured?.height ?? (n as any).data?.height ?? 200
        const ap = absPos(n)
        const x0 = ap.x, y0 = ap.y
        const x1 = x0 + w, y1 = y0 + h
        const inX = fp.x >= x0 - NEAR && fp.x <= x1 + NEAR
        const inY = fp.y >= y0 - NEAR && fp.y <= y1 + NEAR
        if (!inX || !inY) continue
        // 距离（到盒子边缘）小的优先
        const dx = Math.max(x0 - fp.x, 0, fp.x - x1)
        const dy = Math.max(y0 - fp.y, 0, fp.y - y1)
        const d = Math.hypot(dx, dy)
        if (d < hitDist) { hitDist = d; hitId = n.id }
      }
      const rfNode = hitId
        ? (host.querySelector(`.react-flow__node[data-id="${hitId}"]`) as HTMLElement | null)
        : null
      const overEl = rfNode ? (rfNode.querySelector('.canvas-node') as HTMLElement | null) : null
      /* 鼠标在对话框/功能条内部 → 不斜（一边打字一边看卡片歪很干扰） */
      const inOps = !!(overEl && overEl.querySelector('.node-composer:hover, .img-toolbar:hover'))

      /* ⚠️⚠️ **只斜"连接目标"这一个节点**（用户 2026-10-20：
         「拖动连接的那个节点不需要倾斜变化，只有指定连接的那个节点需要 3D 倾斜」）。
         即：**拉线起点不倾斜**；光标移进哪个节点，就斜哪个。 */
      /* ⚠️⚠️ **正在被拖动的节点一律不倾斜**（用户 2026-10-20：「拖动节点刚开始拖动的时候会抖动」）。
         用**端口(＋)当抓手拖节点**时：闸门开了、React Flow 也在连线态，
         节点自己跟着鼠标走 → 我们又给它加倾斜 → 位置每帧都在变 → 抖。
         只有"静止的被指向的节点"才倾斜。 */
      /* ⚠️⚠️ 触发规则（用户 2026-10-21 最后定稿，四条一起）：
         ① 节点默认状态下**不倾斜**
         ② 确认连接（松手连上）后**不倾斜**
         ③ **拖动牵线连接节点的时候倾斜**
         ④ **牵线的那个节点不倾斜**
         → 所以：**只有在连线的过程中**、且命中的是「目标节点」时才斜。
           上一轮加的「hover 靠近有连线的节点就斜」按用户要求**已去掉**。 */
      const isSource = !!hitId && hitId === dragFromIdRef.current
      const shouldTilt = connecting && !!hitId && !isSource
      const next = new Set<HTMLElement>(
        shouldTilt && overEl && !inOps
          && !rfNode?.closest('.node-editing')
          && !rfNode?.classList.contains('dragging')
          ? [overEl] : [])

      /* ⚠️ 绝不"先清空再加"——那会让中间帧 transform 变空（还带 .28s 回正过渡），
         视觉上就是"先躺平再歪"（用户报过的闪烁）。
         ✅ 仍在参与的元素直接改 transform；离开的才复位。 */
      if (next.size === 0) { restoreAll(); return }
      Array.from(tilted).forEach((el) => {
        if (!next.has(el)) { restore(el); tilted.delete(el) }
      })
      for (const t of next) tiltOne(t, e.clientX, e.clientY)
    }

    const onLeave = () => restoreAll()
    /* ⚠️ 松手后必须复位：拉线结束时不会再有 mousemove */
    const onRelease = () => { restoreAll(); connStartedRef.current = false }

    host.addEventListener('mousemove', onMove)
    host.addEventListener('mouseleave', onLeave)
    window.addEventListener('mouseup', onRelease)
    window.addEventListener('pointerup', onRelease)
    return () => {
      host.removeEventListener('mousemove', onMove)
      host.removeEventListener('mouseleave', onLeave)
      window.removeEventListener('mouseup', onRelease)
      window.removeEventListener('pointerup', onRelease)
      restoreAll()
    }
  }, [])

  /* 网格吸附同样持久化：这是用户的摆放偏好，重开画布不该重置。 */
  useEffect(() => {
    try { localStorage.setItem('cv.snapToGrid', snapToGrid ? '1' : '0') } catch { /* 忽略 */ }
  }, [snapToGrid])

  /* ── 小地图定位 ──────────────────────────────────────────────────
     ⚠️⚠️ 必须按按钮**实测坐标**算，不能写死 `!left-3 !bottom-14`：
       左下角那一排有 6 个按钮（资产管理/连线/整理/小地图/网格吸附/缩放），
       小地图按钮在第 4 位。写死 left:12px 实测水平偏 76px、垂直间距 31px。
       而且工具栏按钮一增减（这次就加了「网格吸附」），偏移还会跟着变。
     ⚠️ MiniMap 的基准位置由 React Flow 接管，只能在 style.transform 上叠加相对位移，
       所以这里算的是「差值」而不是绝对坐标。
     ⚠️ transform 里要把「纠正位移」和「滑出动画」**两个 translateY 串起来**，
       写成两个 style 字段会互相覆盖（后者赢）。 */
  const minimapBtnRef = useRef<HTMLButtonElement | null>(null)
  /** 小地图的 left/top（视口坐标，配合 position:fixed）。null = 还没量到。 */
  const [minimapPos, setMinimapPos] = useState<{ left: number; top: number } | null>(null)
  useEffect(() => {
    if (!minimapOpen) { setMinimapPos(null); return }
    const place = () => {
      const btn = minimapBtnRef.current?.getBoundingClientRect()
      const el = document.querySelector<HTMLElement>('.react-flow__minimap')
      if (!btn || !el) return
      /* ⚠️⚠️ 这里**不能用 `el.offsetParent`**：
         小地图改成 `position:fixed` 之后，offsetParent 会变成 null，
         于是 place() 直接 return、`minimapPos` 永远是 null → 一直用兜底坐标
         （实测 left 卡在 12px、水平偏 76px）。
         ✅ fixed 定位下本来就只需要**视口坐标**，不需要任何包含块 ——
            直接拿按钮的 getBoundingClientRect 算就行。 */
      const GAP = 8
      const MM_W = el.offsetWidth || 168
      const MM_H = el.offsetHeight || 116
      const left = Math.round(btn.x + btn.width / 2 - MM_W / 2)
      const top = Math.round(btn.y - GAP - MM_H)
      setMinimapPos((old) => {
        const n = { left, top }
        return old && old.left === n.left && old.top === n.top ? old : n
      })
    }
    place()
    // 工具栏按钮增减、窗口缩放都会挪动按钮的位置
    const ro = new ResizeObserver(place)
    if (minimapBtnRef.current) ro.observe(minimapBtnRef.current)
    window.addEventListener('resize', place)
    const t = setInterval(place, 1000)     // 兜底：按钮挪了但尺寸没变时也能跟上
    return () => { ro.disconnect(); window.removeEventListener('resize', place); clearInterval(t) }
  }, [minimapOpen])
  const [railOpen, setRailOpen] = useState(false)       // 左侧工作区默认收起，点顶部条按钮才展开
  const [logOpen, setLogOpen] = useState(false)
  const [libraryOpen, setLibraryOpen] = useState(false)
  /* 打开素材库时记住「菜单所在位置」—— 选中素材后要插在那儿（用户 2026-10-18）。 */
  const libAnchorRef = useRef<{ x: number; y: number } | null>(null)
  const setLibAnchor = (p: { x: number; y: number } | null) => { libAnchorRef.current = p }
  const [styleLibOpen, setStyleLibOpen] = useState(false)
  const [libMenuOpen, setLibMenuOpen] = useState(false)   // dock 上的「素材库」弹出菜单
  /* dock 新增的四个面板（2026-10-21 按 LibTV 参考图 1:1 复刻） */
  const [modeMenuOpen, setModeMenuOpen] = useState(false)     // 操作方式：移动 / 抓手工具
  const [helpMenuOpen, setHelpMenuOpen] = useState(false)     // 问号下拉（只留「使用说明」）
  const [roleOpen, setRoleOpen] = useState(false)             // 角色库
  const [historyOpen, setHistoryOpen] = useState(false)       // 生成历史
  const [shortcutsOpen, setShortcutsOpen] = useState(false)   // 快捷键（可自定义）
  const [guideOpen, setGuideOpen] = useState(false)           // 使用说明
  /* ⚠️ 2026-10-21：dock 的白底「+」点开后应该是 **LibTV 的「添加节点」大面板**
     （标题 + 大图标列表 + 添加资源组），而不是右键菜单那套小东西。 */
  const [addPanelOpen, setAddPanelOpen] = useState(false)
  const dockAddRef = useRef<HTMLButtonElement | null>(null)
  const [addPanelPos, setAddPanelPos] = useState<{ left: number; bottom: number
    top?: number; right?: number; side?: 'top' | 'bottom' | 'left' | 'right' } | null>(null)
  /* ⚠️ 2026-10-21 用户：「当我们的画布页面没有节点的时候在 dock 上方 2px 的地方温馨提示，
     点击返回节点调整到存在节点适合屏幕的地方」。
     → 画布上有节点、但**当前视野里一个都看不到**时，在 dock 正上方 2px 处弹一条提示：
       「当前视野没有节点」+「返回节点」（= fitView 适应屏幕）+ ✕（关掉）。 */
  const [emptyView, setEmptyView] = useState(false)
  const [emptyViewClosed, setEmptyViewClosed] = useState(false)


  /* ⚠️ 2026-10-21 用户：「展开跟图形按钮对不上，全部都是居中的位置」——
     原来三个弹出菜单都写死 `left-1/2 -translate-x-1/2`（相对整条 dock 居中），
     所以不管点哪个按钮，菜单都弹在正中间。
     ✅ 改成用锚点定位（useAnchoredPanelPos）：菜单中心线对准**被点的那个按钮**。 */
  const dockModeRef = useRef<HTMLButtonElement | null>(null)
  const dockLibRef = useRef<HTMLButtonElement | null>(null)
  const dockHelpRef = useRef<HTMLButtonElement | null>(null)
  const dockShortcutsRef = useRef<HTMLButtonElement | null>(null)
  /* ⚠️ dock 换位置 → 弹层方向跟着换（用户 2026-10-22）：
     底部 dock 向上弹 / 顶部 dock 向下弹 / 左侧向右弹 / 右侧向左弹。 */
  const panelSide: 'top' | 'bottom' | 'left' | 'right' =
    dockPos === 'top' ? 'bottom' : dockPos === 'left' ? 'right' : dockPos === 'right' ? 'left' : 'top'
  const modePos = useAnchoredPanelPos(dockModeRef, 200, 'anchor', panelSide)
  const libPos = useAnchoredPanelPos(dockLibRef, 268, 'anchor', panelSide)
  const helpPos = useAnchoredPanelPos(dockHelpRef, 168, 'anchor', panelSide)
  /* ⚠️ 快捷键面板：**1400×950**、在**视口里居中**（左右留白相等），
     底部尖角用返回的 tipX 继续精确指向按钮。
     ⚠️ 第二个参数是面板宽度（渲染宽度必须一致），第三个 'center' = 不以按钮为中心。 */
  /* ⚠️ 宽度参数必须与**实际渲染宽度**一致（面板是 `min(1200px, 100vw-16px)`），
     不一致会让 left 的计算偏掉（实测左侧 dock 时面板贴到屏幕左缘）。 */
  const shortcutsPos = useAnchoredPanelPos(dockShortcutsRef, 1200, 'center', panelSide)
  const [libMenuView, setLibMenuView] = useState<'root' | 'effects'>('root')
  const [toast, setToast] = useState('')
  // 对齐工具栏的展开态（框选≥2 个节点时在选区上方浮现）
  const [alignMenu, setAlignMenu] = useState(false)
  const seenDoneTasks = useRef<Set<string>>(new Set())
  const tasksInited = useRef(false)
  const deletedNodeIdsRef = useRef<Set<string>>(new Set())
  const deletedEdgeIdsRef = useRef<Set<string>>(new Set())
  /* 框选松手后浏览器可能补一次 pane click。我们只吞掉「**落在选区内**」的那次
     —— 用户明确要求「左键点框内空白处要能取消框选」，如果无脑吞掉所有第一次点击，
     就会表现成「要点两次才取消」。
     存 null 表示不抑制。 */
  const suppressPaneClickRef = useRef<{ x: number; y: number } | null>(null)
  /* ⚠️ 框选组 ⊕ 上的一次「按下-松开」会紧跟一次 pane click（浏览器补发的），
     若不吞掉就会 clearSelection → **框选直接被结束**（用户 2026-10-22：
     「我长按⊕ 直接结束框选了」）。用独立标志无条件吞掉那一次。 */
  const groupLinkClickRef = useRef(false)
  // 撤销历史（Ctrl+Z）与剪贴板（Ctrl+C / Ctrl+V）
  const historyRef = useRef<{ nodes: Node[]; edges: Edge[] }[]>([])
  const histIdxRef = useRef(-1)
  const lastSnapRef = useRef('')
  const clipboardRef = useRef<{ nodes: any[]; edges: any[] } | null>(null)
  const wrapper = useRef<HTMLDivElement>(null)
  const rf = useReactFlow()

  const sidebarOpen = useApp((s) => s.sidebarOpen)
  const setSidebarOpen = useApp((s) => s.setSidebarOpen)
  const setSettingsOpen = useApp((s) => s.setSettingsOpen)
  const theme = useApp((s) => s.theme)
  const canvasMode = useApp((s) => s.canvasMode)
  const setCanvasMode = useApp((s) => s.setCanvasMode)
  // LibTV 风格：左键拖空白 = 框选；空格/中键 = 平移。经典：左键拖空白 = 平移；Shift+左键 = 框选
  const isLibtvMode = canvasMode === 'libtv'
  // 画布上是否存在真实节点（排除拉线时的临时 ghost 节点）：
  // 空画布时 libtv 模式的左键要退回平移，否则框选无法开始、画布拖不动
  const hasAnyNode = useMemo(
    () => nodes.some((n) => !String(n.id).startsWith('ghost_')),
    [nodes],
  )

  // 切换操作方案后给一条提示，避免"画布突然拖不动了"的困惑
  const [modeHint, setModeHint] = useState('')
  const prevModeRef = useRef(canvasMode)
  useEffect(() => {
    if (prevModeRef.current === canvasMode) return
    prevModeRef.current = canvasMode
    setModeHint(isLibtvMode
      ? '已切换为 LibTV 操作：左键拖动＝框选节点 · 空格（或中键）拖动＝平移画布'
      : '已切换为经典操作：左键拖动＝平移画布 · Shift＋左键＝框选节点')
    const t = setTimeout(() => setModeHint(''), 6000)
    return () => clearTimeout(t)
  }, [canvasMode, isLibtvMode])

  // -- 乐观锁（CAS）：记录服务端版本号，保存时带上，冲突则停下来问用户 --
  //后端 put_graph 不符时返回 409。此前只能靠给 fileId / width/height 打保护补丁，
  // 那是治标；这里换成真正的版本号。
  const [revision, setRevision] = useState<number | null>(null)
  const [conflict, setConflict] = useState<{ server: number; yours: number } | null>(null)
  // 冲突时暂停自动保存，避免反复 409 刷屏
  const savePausedRef = useRef(false)
  /** 「自己跟自己的冲突」自动重试的额度（保存成功后还原，见 handleSaveResult）。
   *  ⚠️ 额度只给 1 次时，**两个标签页开着同一个画布**会必然耗尽 → 弹冲突框
   *  且 savePausedRef=true（自动保存暂停、后续改动悄悄丢）。实测一个画布被存到
   *  revision 3431、66 次 409 就是这么来的。给足几次让「对齐版本号重发」能收敛。 */
  const conflictRetryRef = useRef(0)
  /** 自动重试的额度上限：连续这么多次还对不齐，才认定「真的有别人在改」 */
  const CONFLICT_RETRY_MAX = 8
  /** 同一时刻在飞的保存请求；以及飞行中又有改动时的「跑完再来一次」标记 */
  const inFlightRef = useRef<Promise<unknown> | null>(null)
  const queuedRef = useRef(false)
  /** 409 后要对齐到的版本号（由 handleSaveError 写入，在 finally 里重发） */
  const retryRevRef = useRef<number | null>(null)
  /**
   * 最后一次**成功保存**的内容指纹（节点/连线/已删除标记/视口）。
   *
   * 为什么必须有它：保存成功会 setRevision → 依赖 saveNow 的那个
   * 「离开画布时落盘」的 useEffect 走 cleanup → cleanup 里又 flush() 一次 →
   * 又发一个 PUT → 又 setRevision……**内容没变也会无限发下去**
   * （实测 1 秒内几百次 PUT，日志被 409 刷爆）。有了指纹，内容没变就直接跳过。
   */
  const savedFpRef = useRef('')

  /** 统一的保存请求体（save 与 persistGraph 共用，避免两处漂移） */
  const buildPayload = useCallback(() => ({
    nodes: nodes.map((n) => {
      const isGroup = n.type === 'group'
      // 组容器的尺寸不在 data 里，而在 style（React Flow 决定命中区域的依据）。
      // 落库时借用 width/height 两列，加载时再还原成 style（见 hydrateNodes）。
      const gs = (n.style || {}) as { width?: number; height?: number }
      /* 动态端口（用户 2026-10-18 加）：左右两列端口的 id 列表。
         ⚠️ 后端 nodes 表**没有 ports 列**，只存 `meta`（整列往返的自由 JSON），
         所以这里必须**同时**写进 meta.ports，否则保存时被丢掉 →
         表现为「加了端口、刷新后端口没了」。读取时后端会把它提升回 data.ports。 */
      const ports = n.data.ports && typeof n.data.ports === 'object'
        ? {
            inputs: Array.isArray((n.data.ports as any).inputs)
              ? (n.data.ports as any).inputs.filter((x: unknown) => typeof x === 'string') : [],
            outputs: Array.isArray((n.data.ports as any).outputs)
              ? (n.data.ports as any).outputs.filter((x: unknown) => typeof x === 'string') : [],
          }
        : null
      const meta = { ...(n.data.meta || {}) }
      if (ports) meta.ports = ports
      return {
        id: n.id, type: n.type!, position: n.position,
        // 编组层级：不带上 parentId，刷新后子节点全部回到顶层 = 「自动解组」
        parentId: n.parentId ?? null,
        colorKey: isGroup ? (n.data.colorKey || 'gray') : null,
        data: {
          title: n.data.title || '', content: n.data.content || '',
          fileId: n.data.fileId || null, meta,
          width: (isGroup ? (gs.width ?? n.data.width) : n.data.width) || null,
          height: (isGroup ? (gs.height ?? n.data.height) : n.data.height) || null,
          ports,
        },
      }
    }),
    edges: edges.map((e) => ({
      id: e.id, source: e.source, target: e.target,
      sourceHandle: e.sourceHandle || null, targetHandle: e.targetHandle || null,
    })),
    deletedNodeIds: Array.from(deletedNodeIdsRef.current),
    deletedEdgeIds: Array.from(deletedEdgeIdsRef.current),
    viewport: rf.getViewport(),
    baseRevision: revision,
  }), [nodes, edges, rf, revision])

  /** 处理一次保存响应：更新 revision；409 则暂停自动保存并提示 */
  const handleSaveResult = useCallback((r: any) => {
    if (r && typeof r.revision === 'number') setRevision(r.revision)
    conflictRetryRef.current = 0      // 保存成功 = 版本已对齐，恢复一次自动重试的额度
    return r
  }, [])

  const handleSaveError = useCallback((e: any) => {
    const detail = e?.detail
    if (detail && typeof detail === 'object' && typeof detail.serverRevision === 'number') {
      // 409：服务端版本号比我们新。**多数情况下不是别人在改**，而是我们自己
      // 上一个还在飞的保存刚把版本号 +1（并发 PUT 带同一个 baseRevision）。
      // 这种自己跟自己的冲突不该弹框打断用户，对齐版本号重试一次就好。
      // 真正的重发放在 persistGraph 的 finally 里（要等在飞的请求先落地，
      // 否则重发又会被合并掉、带着旧版本号再撞一次 409）。
      if (conflictRetryRef.current < CONFLICT_RETRY_MAX) {
        conflictRetryRef.current += 1
        retryRevRef.current = detail.serverRevision
        setRevision(detail.serverRevision)
        // ⚠️ 这里之前**一句日志都没有** —— 浏览器控制台只会显示一条裸的
        // 「Failed to load resource: 409」，用户完全不知道自己画布在反复冲突
        // （实测一个画布被存到 revision 3431、66 次 409）。留一条 info 说明。
        console.info(`[保存] 版本号已自动对齐：本地 ${detail.yourRevision} → 服务端 ${detail.serverRevision}，正在重发`)
        return
      }
      // 重试后仍冲突：确实有另一处在写（另一个标签页/设备），停下来问用户
      savePausedRef.current = true
      console.warn('[保存] 重试后仍冲突，疑似另一个标签页正在编辑同一画布，已暂停自动保存',
        { server: detail.serverRevision, yours: detail.yourRevision })
      setConflict({ server: detail.serverRevision, yours: detail.yourRevision })
      return
    }
    console.error('保存失败', e)
  }, [])

  // -- 加载（含视口恢复） --
  useEffect(() => {
    api.get('/api/canvases').then((r) => {
      const c = r.canvases.find((x: { id: string }) => x.id === canvasId)
      if (c) setName(c.name)
    })
    api.get(`/api/canvases/${canvasId}/graph`).then((r) => {
      const loadedNodes = hydrateNodes(r.nodes)
      setNodes(loadedNodes)
      /* ⚠️⚠️ **自愈：丢掉「悬空边」**（用户 2026-10-20 报「连线有问题」）。
         悬空边 = source 或 target 指向**已不存在的节点**（多见于删过节点的画布）。
         实测两张画布各有一条，其中一条 `source` 节点已被删 —— React Flow 会照着
         陈旧的坐标把线画出去，终点是个蓝点，看着就像"线凭空长出来"。
         ✅ 这里直接过滤；因为下面有 `[nodes, edges] → save()` 的自动保存，
            过滤结果会自动回写，下次打开就干净了。 */
      const aliveIds = new Set(loadedNodes.map((n) => n.id))
      const rawEdges: any[] = r.edges || []
      const aliveEdges = rawEdges.filter(
        (e) => aliveIds.has(e.source) && aliveIds.has(e.target))
      if (aliveEdges.length !== rawEdges.length) {
        console.warn(
          `[canvas] 清理悬空连线 ${rawEdges.length - aliveEdges.length} 条` +
          `（源或目标节点已不存在）`)
      }
      /* 所有边统一走 FlowEdge（用户 2026-10-18 的流光粒子）。
         ⚠️ 必须**加载时**就给 type:'flow' —— 不然只有本次新建的边是流光，
         刷新后老边会退回 React Flow 默认样式（实测 testid 变成 rf__edge-*）。 */
      setEdges(aliveEdges.map((e: any) => ({
        ...e,
        type: 'flow',
        // style.flow 决定「是否要播一次动画」；加载的历史连线不设 → 只显示静态线条
        style: e.style ?? undefined,
      })))
      if (typeof r.revision === 'number') setRevision(r.revision)
      deletedNodeIdsRef.current.clear()
      deletedEdgeIdsRef.current.clear()
      /* 换画布 → 清空生成进度中心（上一张画布的任务不该混进这一张的对话栏）。
         节点组件那些上报 effect 会随画布卸载/重挂而重新注册，不会重复计数。 */
      genResetTasks()
      const vp = r.viewport
      setLoaded(true)
      /* ⚠️⚠️ 视口恢复**必须和 setNodes 同一帧生效**（用户 2026-10-21
         「打开存在节点的画布会出现抖动」）。
         原来这里写的是 `setTimeout(() => rf.setViewport(vp), 50)`：
         那 50ms 里 React 已经把节点画出来了，但视口还是 React Flow 的**默认值**
         （zoom=1、原点居中）→ 屏幕上先出现「节点堆在中间」，下一帧又整体跳到
         上次保存的位置。用户看到的就是「从合适的位置又调整回上一次显示的位置」。
         ⚠️ 为什么延迟当初是为了等节点量出尺寸（fitView 需要真实宽高）；
            但 setViewport 只是**恢复已保存的视口**、不需要尺寸，
            所以这里可以直接同步调（React Flow 内部有 store，setNodes 尚未 commit 时
            也能接受，视口会随节点一起在下一帧生效 —— 不会闪）。
         fitView 那条分支**仍需延迟**（它要量节点包围盒，必须等 DOM 挂载完）。 */
      if (vp && typeof vp.x === 'number' && (vp.x !== 0 || vp.y !== 0 || vp.zoom !== 1)) {
        rf.setViewport(vp)
      } else if (r.nodes.length > 0) {
        /* 首次进入/没有保存过视口 → fitView。必须等节点真正挂载才能量到包围盒。 */
        setTimeout(() => rf.fitView({ padding: 0.25, maxZoom: 1 }), 50)
      }
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canvasId])

  /* ⚠️⚠️ 双击节点卡片 → **放大到 161%**（用户 2026-10-22：「双击快速点击任意节点卡片
     任意处可以放大到161%」）。

     为什么用**捕获阶段的原生 dblclick**，而不是 React Flow 的 `onNodeDoubleClick`：
       节点内部有 29 处 `onDoubleClick`，绝大多数带 `e.stopPropagation()`
       （见 nodes.tsx：功能条/输入框/参数面板/缩略图…）—— 它们是有意为之，
       用来避免「双击功能条时误进编辑态」。
       冒泡路径被它们截断 → RF 的 onNodeDoubleClick **收不到**。
       实测：图片节点能过（双击点恰好没被覆盖），video/text 节点停在 1.1936 原地不动。
     ✅ 捕获阶段（`capture: true`）先于冒泡执行，一定能收到；
        同时用 `closest(...)` 精确排除不该触发缩放的目标，保持原有交互不变。

     锚点：不是画布中心，而是**双击的那一点**——
       直接 `rf.zoomTo(1.61)` 会把手指按着的那块甩到别处。
       反解 `screen = flow×zoom + translate` → flow = (screen − translate) / zoom，
       新视口取 flow 不变、只换 zoom 与 translate。 */
  useEffect(() => {
    const host = wrapper.current
    if (!host) return
    const ZOOM_TO = 1.61
    /* 这些地方双击是**别的功能**（进编辑态/开弹层/选缩略图），不能顺带缩放画布 */
    const SKIP = [
      '.img-toolbar', '.edit-toolbar', '.node-composer', '.node-title',
      '.vid-param', '.vid-mode', '.vid-mlist', '.param-panel', '.model-panel',
      '.port-plus-dot', '.react-flow__handle', '.group-node-head',
      '.ag-ta', '.ref-input', '.canvas-float-bar', '.add-node-panel',
      '.node-popout', '.fs-panel', '.fs-mask', '.edge-scissor',
      '.group-drag-band', '.group-grip-handle',
    ].join(',')
    const onDbl = (e: MouseEvent) => {
      const t = e.target as HTMLElement | null
      /* 必须落在节点卡片上 */
      const node = t?.closest?.('.react-flow__node') as HTMLElement | null
      if (!node) return
      /* 落在上面那些「自带双击功能」的元素上 → 放行给它们，不缩放 */
      if (t?.closest?.(SKIP)) return
      const wrapRect = host.getBoundingClientRect()
      const ax = e.clientX - wrapRect.left
      const ay = e.clientY - wrapRect.top
      const vp = rf.getViewport()
      const fx = (ax - vp.x) / vp.zoom
      const fy = (ay - vp.y) / vp.zoom
      rf.setViewport(
        { x: ax - fx * ZOOM_TO, y: ay - fy * ZOOM_TO, zoom: ZOOM_TO },
        { duration: 220 },
      )
    }
    host.addEventListener('dblclick', onDbl, true)
    return () => host.removeEventListener('dblclick', onDbl, true)
  }, [rf])

  // -- 保存（结构/位置变化停止 800ms 后；视口变化单独节流保存） --
  const saveTimer = useRef<number>(0)

  /**
   * 真正发请求的那一步（save 与 saveNow 共用）。
   *
   * 关键：**同一时刻只允许一个 PUT 在飞**。
   * 之前没有这个约束，两次保存（例如「加节点」与「视口变化」）会带着同一个
   * baseRevision 并发发出去；服务端每次保存都会把版本号 +1，于是后到的那个必然
   * 409，而它的 revision 是旧的 → 之后每次保存都 409，改动就**悄悄丢了**
   * （右键新建的节点看得见、刷新就没了）。这里把并发合并成「在飞 + 跑完再来一次」，
   * 第二次会用第一次响应里带回来的新版本号，所以不会冲突。
   *
   * @param revOverride 已知的正确版本号（409 自动重试时用，避免等 state 刷新）
   */
  const persistGraph = useCallback((revOverride?: number) => {
    if (savePausedRef.current) return Promise.resolve(null)
    if (inFlightRef.current) {
      queuedRef.current = true
      return inFlightRef.current
    }
    const payload = revOverride === undefined
      ? buildPayload()
      : { ...buildPayload(), baseRevision: revOverride }
    // 内容指纹：与上一次**成功保存**的内容完全一致就什么都不用发（见 savedFpRef 注释）。
    // ⚠️ 指纹判断必须**对 revOverride 也生效**（只换版本号、内容没变就别重发）。
    //    之前写成 `revOverride === undefined && fp === savedFp` ——
    //    而 409 的「对齐版本号重发」正好带 revOverride，于是**每次 409 都无条件重发**，
    //    即使内容一个字节都没变 → 两个标签页会无限互相踩版本号、
    //    409 自我放大（实测一个画布被存到 revision 3431、66 次 409，两页都弹冲突框）。
    const fp = JSON.stringify([
      payload.nodes, payload.edges, payload.deletedNodeIds, payload.deletedEdgeIds, payload.viewport,
    ])
    if (fp === savedFpRef.current) {
      // 内容没变，只需把本地版本号对齐到服务端，不必再发一次请求
      if (revOverride !== undefined) setRevision(revOverride)
      return Promise.resolve(null)
    }
    // keepalive：页面卸载（F5 刷新 / 关标签）时浏览器仍会把请求发出去，
    // 否则未完成的 PUT 会被直接取消，改动丢失。
    const p = api.put(`/api/canvases/${canvasId}/graph`, payload, { keepalive: true } as any)
      .then((r) => { savedFpRef.current = fp; return handleSaveResult(r) })
      .catch(handleSaveError)
      .finally(() => {
        inFlightRef.current = null
        // 优先级：409 后的「对齐版本号重发」> 排队中的普通保存
        const rv = retryRevRef.current
        retryRevRef.current = null
        if (rv !== null) {
          void persistGraphRef.current?.(rv)
        } else if (queuedRef.current) {
          queuedRef.current = false
          void persistGraphRef.current?.()      // 用最新 state 再存一次
        }
      })
    inFlightRef.current = p
    return p
  }, [buildPayload, canvasId, handleSaveResult, handleSaveError])
  // 供 handleSaveError 重试 / finally 里「再跑一次」自引用（回调里拿最新那份）
  const persistGraphRef = useRef(persistGraph)
  useEffect(() => { persistGraphRef.current = persistGraph }, [persistGraph])

  /** 立即保存，跳过防抖：删除节点、离开画布时调用，避免「删了又复活」 */
  const saveNow = useCallback(() => {
    window.clearTimeout(saveTimer.current)
    return persistGraph()
  }, [persistGraph])

  // 事件监听器（node:delete / beforeunload）里只能拿到注册那一刻的闭包，
  // 用 ref 转发，保证调用时用的是【最新的】nodes/edges
  const saveNowRef = useRef(saveNow)
  useEffect(() => { saveNowRef.current = saveNow }, [saveNow])

  /* ── 桌面端：主进程要关窗了 → **先把画布存下来**再退出 ─────────
     用户 2026-10-25：「关闭过后是彻底关闭同时保存画布」。
     主进程会发 'win:before-close'，这里保存完回 ack，主进程才继续关。 */
  useEffect(() => {
    const api = (window as unknown as {
      eliaDesktop?: { win?: { onBeforeClose?: (cb: () => void) => (() => void); ackBeforeClose?: () => void } }
    }).eliaDesktop
    if (!api?.win?.onBeforeClose) return
    return api.win.onBeforeClose(() => {
      void (async () => {
        try { await saveNowRef.current() } catch { /* ignore */ }
        api.win?.ackBeforeClose?.()
      })()
    })
  }, [])

  const save = useCallback(() => {
    window.clearTimeout(saveTimer.current)
    saveTimer.current = window.setTimeout(() => { void persistGraph() }, 800)
  }, [persistGraph])

  useEffect(() => { if (loaded) save() }, [nodes, edges, loaded])

  // 离开画布（路由切换/关闭）时强制落盘一次，兜住防抖窗口内的改动
  useEffect(() => {
    // ⚠️ 图还没加载完时**不能**落盘：此刻 nodes 仍是 []，一旦把这份空节点表 PUT 回去，
    // 后端就先把画布清空了（内存里的节点稍后再存回去，所以最终会自愈、用户基本察觉不到，
    // 但中间那一瞬间读接口/分享链接会看到空画布）。用 ref 读最新的 loaded。
    const flush = () => { if (loadedRef.current) void saveNow() }
    window.addEventListener('beforeunload', flush)
    window.addEventListener('pagehide', flush)
    return () => {
      window.removeEventListener('beforeunload', flush)
      window.removeEventListener('pagehide', flush)
      flush()
    }
  }, [saveNow])
  useEffect(() => {
    if (!loaded) return
    const t = setTimeout(save, 1500)
    return () => clearTimeout(t)
  }, [loaded]) // 视口变化由 onMove 节流触发 save
  /* 节点内的浮层（功能条 / 对话框）也要反向缩放 —— 把 1/zoom 写进 CSS 变量，
     由 index.css 的 `.node-composer` / `.img-toolbar` 用 `zoom` 消费。
     与 placeZoomBar 用同一套夹取范围，保证两类浮层视觉一致。
     ⚠️ 功能条「避让标题」也靠这个变量：index.css 里
        `.img-toolbar{ top: calc(-1 * (5px + 17px + (35px + 8px) * var(--cv-inv))) }`
        —— 位置纯 CSS 算，浏览器自己插值过渡。
        （曾用 JS 量 getBoundingClientRect 逐帧写 style.top，两处坑：
          首次点击时功能条才挂载、effect 还没跑 → 闪一下压住标题；
          每帧写 top 会打断 transition → 缩放时一格一格地跳。已删除。） */
  useLayoutEffect(() => {
    const el = wrapper.current
    if (!el) return
    const z = rf.getZoom() || 1
    el.style.setProperty('--cv-inv', String(Math.min(1.7, Math.max(0.7, 1 / z))))
    /* ⚠️⚠️ **`--cv-inv-raw` 不夹到 1.7**（2026-10-22 对齐 LibTV）：
       LibTV 的节点对话框（composer）屏幕宽度在 0.347 / 0.5 两档缩放下**恒定 635px**
       → 说明它用完整的 1/zoom 补偿。我们的 `--cv-inv` 上限 1.7，
         缩到 50% 时只补偿 1.7/2 = 85% → 对话框屏幕宽从 1003 掉到 877（缩了 13%）。
       这里保留一个宽松的 0.5~3 夹取，既保证 50% 及更小时完全补偿，又不至于极端缩放撑爆屏幕。 */
    el.style.setProperty('--cv-inv-raw', String(Math.min(3, Math.max(0.5, 1 / z))))
  }, [viewportTick, viewMoving, loaded, rf])

  const onMoveStart = useCallback(() => setViewMoving(true), [])
  /* 平移/缩放**过程中**也要持续重算连线的靠近状态。
     ⚠️ 拖动画布时鼠标在动，但 `mousemove` 只更新「鼠标位置」，
        线在屏幕上的位置要等这一帧 transform 应用后才准 —— 只在 onMoveEnd 补一刀的话，
        拖动过程中连线会「粘」在旧位置上（看起来像粒子不跟手、拖完才跳过去）。
     ⚠️ `--cv-inv` 也得每帧跟：它决定功能条的反向缩放**和避让标题的 top**
        （index.css 的 calc）。只等 onMoveEnd 更新的话，缩放全过程功能条都是旧尺寸/旧位置，
        松手才「啪」地跳一下。直接改 DOM 不走 setState，避免每帧重渲染整个画布。 */
  const onViewMove = useCallback(() => {
    const el = wrapper.current
    if (el) {
      const z = rf.getZoom() || 1
      el.style.setProperty('--cv-inv', String(Math.min(1.7, Math.max(0.7, 1 / z))))
      el.style.setProperty('--cv-inv-raw', String(Math.min(3, Math.max(0.5, 1 / z))))
    }
    revalidateEdges()
  }, [rf])
  const onMoveEnd = useCallback(() => {
    setViewMoving(false)
    if (loaded) save()
    setViewportTick((t) => t + 1)     // 平移/缩放结束后重算框选包围框的屏幕位置
    /* ⚠️ 必须在这里重算连线的「鼠标靠近」状态（用户 2026-10-18 实测报过
       「拖动画布流动就消失、松手停下也不恢复」）：
         平移/缩放改变了线在屏幕上的位置，但**鼠标没动** → 不会有 mousemove →
         只靠 mousemove 判定的 hover 状态会永远停在错的值上。
       松手后鼠标通常也不动，所以这里用「记住的最后鼠标位置」重新判定。 */
    revalidateEdges()
  }, [loaded, save])

  // -- 撤销历史（Ctrl+Z）：结构/位置停止变化 400ms 后记一个快照 --
  useEffect(() => {
    if (!loaded) return
    const t = setTimeout(() => {
      const snap = JSON.stringify({ n: nodes, e: edges })
      if (snap === lastSnapRef.current) return
      lastSnapRef.current = snap
      historyRef.current = historyRef.current.slice(0, histIdxRef.current + 1)
      historyRef.current.push({
        nodes: JSON.parse(JSON.stringify(nodes)),
        edges: JSON.parse(JSON.stringify(edges)),
      })
      if (historyRef.current.length > 60) historyRef.current.shift()
      histIdxRef.current = historyRef.current.length - 1
    }, 400)
    return () => clearTimeout(t)
  }, [nodes, edges, loaded])

  const flashToast = useCallback((msg: string) => {
    setToast(msg)
    // ⚠️ 3 秒：「Ctrl+Z 可恢复」这句要让人读完（原 2.2s 太快）
    window.setTimeout(() => setToast(''), 3000)
  }, [])
  // 挂到 window：画布节点组件（nodes.tsx）也需要 toast，不想层层传 props
  useEffect(() => {
    (window as unknown as { flashToast?: (m: string) => void }).flashToast = flashToast
  }, [flashToast])

  const restoreSnapshot = useCallback((snap: { nodes: Node[]; edges: Edge[] }) => {
    // 撤销后必须清掉"已删除"标记，否则被恢复的节点会在下一次保存时又被删掉
    deletedNodeIdsRef.current.clear()
    deletedEdgeIdsRef.current.clear()
    // 撤销可能把「已删除的图片节点」带回来 —— 它在被删时把素材库里的文件隐藏了，
    // 这里把快照中出现的所有 fileId 都恢复一次（幂等，多恢复无害），
    // 让素材库和画布重新一致。
    const fids = new Set<string>()
    for (const n of snap.nodes as any[]) {
      const f = n?.data?.fileId
      if (typeof f === 'string' && f) fids.add(f)
      const hist = n?.data?.meta?.imageHistory
      if (Array.isArray(hist)) for (const h of hist) if (typeof h === 'string' && h) fids.add(h)
    }
    fids.forEach((fid) => { void api.post(`/api/files/${fid}/restore`).catch(() => {}) })
    const copy = JSON.parse(JSON.stringify(snap)) as { nodes: Node[]; edges: Edge[] }
    lastSnapRef.current = JSON.stringify({ n: copy.nodes, e: copy.edges })
    setNodes(copy.nodes)
    setEdges(copy.edges)
  }, [setNodes, setEdges])

  const undo = useCallback(() => {
    if (histIdxRef.current <= 0) { flashToast('已经到最早一步了'); return }
    histIdxRef.current -= 1
    restoreSnapshot(historyRef.current[histIdxRef.current])
    flashToast('已撤销上一步')
  }, [restoreSnapshot, flashToast])

  const redo = useCallback(() => {
    if (histIdxRef.current >= historyRef.current.length - 1) { flashToast('已经是最新一步了'); return }
    histIdxRef.current += 1
    restoreSnapshot(historyRef.current[histIdxRef.current])
    flashToast('已重做')
  }, [restoreSnapshot, flashToast])

  // -- 复制 / 粘贴（Ctrl+C / Ctrl+V）：有选中就复制选中，否则复制全部 --
  const copyNodes = useCallback(() => {
    const all = rf.getNodes()
    const sel = all.filter((n) => n.selected)
    const src = sel.length ? sel : all
    if (!src.length) { flashToast('没有可复制的节点'); return }
    const ids = new Set(src.map((n) => n.id))
    const es = rf.getEdges().filter((e) => ids.has(e.source) && ids.has(e.target))
    clipboardRef.current = JSON.parse(JSON.stringify({
      nodes: src.map((n) => ({ id: n.id, type: n.type, position: n.position, data: n.data })),
      edges: es.map((e) => ({
        id: e.id, source: e.source, target: e.target,
        sourceHandle: e.sourceHandle ?? null, targetHandle: e.targetHandle ?? null,
      })),
    }))
    /* 不弹提示（用户 2026-10-19：节点右键菜单的操作不要反馈） */
  }, [rf, flashToast])

  /* 从**系统剪贴板**创建节点（用户 2026-10-18）：
     文本 → 文本节点（内容就是剪贴板文字）；图片 → 图片节点（内容就是那张图）。
     ⚠️ 浏览器不给「粘贴事件」以外的读取权限，必须挂在 `paste` 事件上、
        用 `event.clipboardData` 拿 —— 直接调 navigator.clipboard.read() 会被拦。
     ⚠️ 优先处理**图片文件**：剪贴板里同时可能有图片和它的文件名文本。
     ⚠️ 走 `items` 而不是 `files`：后者在部分平台拿不到（尤其从浏览器里复制图片）。 */
  const pasteFromSystem = useCallback(async (cd: DataTransfer | null, at?: { x: number; y: number }) => {
    /* ⚠️ 落点优先级：右键/菜单给的画布坐标 > Ctrl+V 时给屏幕坐标 > 视口中心。 */
    const pos = at
      ?? (menu ? { x: menu.flowX, y: menu.flowY } : null)
      ?? rf.screenToFlowPosition({ x: window.innerWidth / 2, y: window.innerHeight / 2 })
    /* ⚠️ `cd === null` 说明不是 paste 事件触发的（走的是右键菜单 / Ctrl+V 快捷键）。
       **浏览器只在真实 paste 事件里交出剪贴板内容**，别的地方拿不到
       （`navigator.clipboard.read()` 还会被权限拦）。
       → 明确告诉用户「按 Ctrl+V」，而不是干瘪地报「剪贴板是空的」。 */
    /* ⚠️⚠️ **右键菜单触发时（cd === null）也要能读到剪贴板**（用户 2026-10-18 实测报障：
     *  「右键粘贴并没有出现文本节点或者图片节点」）。
     * 之前这里直接 `flashToast('按 Ctrl+V …')` 就 return 了 ——
     * 也就是说**右键菜单那条路完全没实现**，只有 Ctrl+V 能用。
     *
     * 为什么右键也能读：点击菜单项是**用户手势**，
     * `navigator.clipboard.read()` 正好允许在这种上下文里读。
     * ✅ 所以这里主动去读，拿到就照常建节点。
     */
    if (!cd) {
      try {
        const items = await navigator.clipboard.read()
        const dt = new DataTransfer()
        for (const it of items) {
          const mime = it.types.find((t) => t.startsWith('image/'))
          if (mime) {
            const blob = await it.getType(mime)
            dt.items.add(new File([blob], 'clip.png', { type: mime }))
          }
        }
        const txt = await navigator.clipboard.readText()
        if (txt && txt.trim()) dt.setData('text/plain', txt)
        if (dt.items.length > 0 || dt.getData('text/plain')) {
          cd = dt
        } else {
          flashToast('剪贴板是空的')
          return true
        }
      } catch {
        // 权限被拒（少见：点击属用户手势）→ 明确告诉用户怎么手动做
        flashToast('浏览器未授权读取剪贴板，请按 Ctrl+V 粘贴')
        return true
      }
    }

    // ① 优先：剪贴板里有图片文件
    const items = Array.from(cd.items || [])
    const imgItem = items.find((it) => it.kind === 'file' && it.type.startsWith('image/'))
    if (imgItem) {
      const f = imgItem.getAsFile()
      if (f) {
        try {
          const up = await api.upload(f, 'image')
          const fid = (up as { file_id?: string; id?: string }).file_id
            ?? (up as { id?: string }).id
          if (fid) {
            const nid = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
            setNodes((nds) => [...nds.map((n) => ({ ...n, selected: false })), {
              id: nid, type: 'image', position: pos, selected: true,
              data: { ...emptyData(), title: f.name || '剪贴板图片', fileId: fid,
                      meta: { ...emptyData().meta, touched: true } },
            }])
            flashToast('已粘贴剪贴板图片')
            return true
          }
        } catch (err) {
          flashToast(`图片粘贴失败：${(err as Error).message}`)
          return true
        }
      }
    }

    // ② 其次：纯文本
    const txt = cd.getData('text/plain')
    if (txt && txt.trim()) {
      // 像文件路径/URL 的文本 → 当图片处理（用户从文件管理器复制文件）
      const asPath = txt.trim()
      if (/\.(png|jpe?g|gif|webp|bmp)$/i.test(asPath) && !txt.includes('\n')) {
        flashToast('检测到图片路径，请改用「添加节点 → 上传」')
        return true
      }
      const nid = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
      setNodes((nds) => [...nds.map((n) => ({ ...n, selected: false })), {
        id: nid, type: 'text', position: pos, selected: true,
        data: { ...emptyData(), content: txt, title: '剪贴板文本',
                meta: { ...emptyData().meta, touched: true } },
      }])
      flashToast('已粘贴剪贴板文本')
      return true
    }
    return false
  }, [menu, rf, flashToast, setNodes])

  /* 粘贴**内部剪贴板里的节点**（Ctrl+C / 右键「复制节点」产生的那份）。
   * ⚠️ 与「读系统剪贴板的文字/图片」是两条独立的路，由 pasteNodes 按
   *    「有没有复制过节点」决定走哪条（别按入口判断）。
   * ⚠️ `at` = 右键位置；没有时退回「源位置 +40」。
   */
  const pasteInternalNodes = (
    clip: { nodes: any[]; edges: any[] },
    at?: { x: number; y: number },
  ) => {
    const idMap = new Map<string, string>()
    /* ⚠️⚠️ 落点 = **鼠标当前停留处**（用户 2026-10-18）：
       原来写死 `n.position.x + 40`（源位置右下方偏移 40）——
       不管鼠标在哪都粘在原地方，用户在空白处右键粘贴却粘到别处。
       ✅ 让**第一个被复制节点的左上角**落在鼠标处，其余保持相对位置
          （多选时整组一起粘，不会散开）。 */
    const anchorAt = at ?? null
    const baseX = clip.nodes[0]?.position.x ?? 0
    const baseY = clip.nodes[0]?.position.y ?? 0
    const dx = anchorAt ? anchorAt.x - baseX : 40
    const dy = anchorAt ? anchorAt.y - baseY : 40
    const newNodes = clip.nodes.map((n: any, i: number) => {
      const nid = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}${i}`
      idMap.set(n.id, nid)
      return {
        id: nid,
        type: n.type,
        position: { x: n.position.x + dx, y: n.position.y + dy },
        selected: true,
        data: JSON.parse(JSON.stringify(n.data ?? {})),
      }
    })
    const newEdges = clip.edges
      .filter((e: any) => idMap.has(e.source) && idMap.has(e.target))
      .map((e: any) => ({
        id: `xy-edge__${idMap.get(e.source)}-${idMap.get(e.target)}`,
        source: idMap.get(e.source)!,
        target: idMap.get(e.target)!,
        sourceHandle: e.sourceHandle ?? null,
        targetHandle: e.targetHandle ?? null,
        animated: true,
      }))
    setNodes((nds) => [...nds.map((n) => ({ ...n, selected: false })), ...newNodes])
    setEdges((eds) => [...eds, ...newEdges])
  }

  const pasteNodes = useCallback((at?: { x: number; y: number }) => {
    const clip = clipboardRef.current
    /* ⚠️⚠️⚠️ 优先级（两次改口才对，用户 2026-10-19 纠正）：
     *
     *   1) 内部剪贴板**有节点** → 粘贴**节点**
     *      （「右键 → 复制节点 → 右键 → 粘贴」期望的结果）
     *   2) 内部剪贴板**为空**（没复制过节点）→ 才去读**系统剪贴板**
     *      （「从别处复制一段文字/一张图，右键粘到画布」的场景，用户 2026-10-18 要的）
     *
     * 关键区分是「**有没有复制过节点**」，不是"从哪个入口点的"。
     * ⚠️ 之前我改成「右键一律优先读系统剪贴板」→ 复制了节点却粘出一堆
     *    文字/图片节点，用户报「粘贴出来的是剪贴板的内容」。
     */
    const hasNodes = !!(clip && clip.nodes.length)
    if (!hasNodes) {
      void pasteFromSystem(null, at)      // 没复制过节点 → 读系统剪贴板
      return
    }
    pasteInternalNodes(clip, at)          // 复制过节点 → 粘节点（右键也走这条）
  }, [pasteFromSystem])

  /** 统一的「清除选中」：框选组 + React Flow 节点选中态 + 磁吸/框选类，
   *  避免出现「虚线框没了但节点仍是选中态」造成的卡住感。 */
  const clearSelection = useCallback(() => {
    setSelGroup(null)
    setStemDrag(null)
    stemDraggingRef.current = false
    setNodes((nds) => (nds.some((n) => n.selected) ? nds.map((n) => (n.selected ? { ...n, selected: false } : n)) : nds))
    document.querySelector('.react-flow')?.classList.remove('selecting')
  }, [setNodes])

  // -- 快捷键：Ctrl/⌘ + Z / C / V（输入框内不拦截）--
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // 裸 Esc：关掉右键菜单。按用户要求删掉了「添加节点」面板里的「← 返回」，
      // 面板内就没有退路了，这里补一条（点外面也能关，但 Esc 更快）。
      if (e.key === 'Escape' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        if (menu) { e.preventDefault(); setMenu(null); return }
      }
      const t = e.target as HTMLElement | null
      const tag = t?.tagName
      /* ⚠️⚠️ **输入框里也要放行一小部分快捷键**（2026-10-25 QA 实测）：
         「Ctrl+Enter 生成」的主场景就是**刚在提示词框里打完字顺手按一下**，
         原来这里一律 return → 焦点在 textarea 时按 Ctrl+Enter 完全没反应。
         ✅ 白名单里的照样执行；其余（裸键 V/H/Del、Ctrl+G…）仍不拦，
            否则打字会被当成快捷键。 */
      const inField = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || !!t?.isContentEditable
      const IN_FIELD_ACTIONS: ShortcutAction[] = ['generate']
      /* ⚠️⚠️ **快捷键统一走「配置驱动」**（用户 2026-10-25 QA：「补齐 15 个绑定」）。
         原来这里是一串硬编码 if/else（z/g/y/0/c/v 六个），
         而底部「快捷键」面板却列了 17 项并允许改键 ——
         结果**大部分键位按了没反应，改了也不生效**（只有 undo/redo/fit 三项读配置）。
         ✅ 现在：面板里每一项都带 `action`，这里按 action 分发；
            用户改过的键位立刻生效（`matchShortcut` 会读 localStorage 里的键位）。
         ⚠️ 顺序：先配置驱动，再 Ctrl+C/V 这种面板里没有的固定键，最后 Esc。 */
      {
        const sc = loadShortcuts()
        /* 按面板顺序匹配；命中就交给**最新**实现执行（见 shortcutRef 注释）。 */
        const ORDER: ShortcutAction[] = [
          'undo', 'redo', 'fit', 'zoomIn', 'zoomOut',
          'group', 'ungroup', 'copyNode', 'link', 'newNode',
          'tidy', 'move', 'hand', 'search', 'delete', 'generate',
        ]
        for (const a of ORDER) {
          if (inField && !IN_FIELD_ACTIONS.includes(a)) continue
          if (matchShortcut(sc, a, e)) {
            e.preventDefault()
            shortcutRef.current(a)
            return
          }
        }
      }
      /* 输入框里剩下的（裸键 v/h/Del、Ctrl+C/V…）一律交给浏览器/输入控件自己处理 */
      if (inField) return
      const k = e.key.toLowerCase()
      /* 面板里没有、但一定要有的固定键 */
      if ((e.ctrlKey || e.metaKey) && k === 'c') { e.preventDefault(); copyNodes(); return }
      if ((e.ctrlKey || e.metaKey) && k === 'v') { e.preventDefault(); pasteNodes(); return }
      if (k === 'escape') {
        // 兜底：Esc 一次性清掉所有选中/菜单/连线菜单，避免任何卡住状态
        e.preventDefault()
        clearSelection()
        setMenu(null); setShiftMenu(null); setNodeCtxMenu(null)
        closeConnectMenu()
        window.dispatchEvent(new CustomEvent('video-node:close'))
        window.dispatchEvent(new CustomEvent('node-panel:close'))
        return
      }
      /* 没被配置命中的 Ctrl+Y（老习惯的「重做」）兜底 */
      if ((e.ctrlKey || e.metaKey) && k === 'y') { e.preventDefault(); redo() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [undo, redo, copyNodes, pasteNodes, rf, clearSelection, menu])

  /* ⚠️⚠️ **系统剪贴板粘贴**（用户 2026-10-18）：
     浏览器只在**真实的 paste 事件**里交出剪贴板内容，
     `navigator.clipboard.read()` 会被权限拦掉（而且要用户额外授权）。
     ✅ 所以挂 window 的 paste 事件、用 `e.clipboardData` 拿。
     ⚠️ 内部剪贴板（Ctrl+C 复制的节点）优先 —— 那是用户显式复制的东西，
        优先级高于系统剪贴板里的文本。
     ⚠️ 不 preventDefault：让输入框里的正常粘贴照旧正常工作（这里只拦画布外的场景）。 */
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      // 正在输入框里打字 → 交给输入框自己处理，别在画布上凭空造节点
      const t = e.target as HTMLElement | null
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return
      // 内部剪贴板里有节点 → 用内部那份（Ctrl+C 的），不动系统剪贴板
      const clip = clipboardRef.current
      if (clip && clip.nodes.length) return
      const cd = e.clipboardData
      if (!cd) return
      const hasImg = Array.from(cd.items || [])
        .some((it) => it.kind === 'file' && it.type.startsWith('image/'))
      const hasTxt = !!cd.getData('text/plain')?.trim()
      if (!hasImg && !hasTxt) return
      e.preventDefault()
      void pasteFromSystem(cd)
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
  }, [pasteFromSystem])

  // -- 视频任务完成提醒（哪个账号消耗了多少额度） --
  useEffect(() => {
    let stop = false
    const tick = async () => {
      try {
        const r = await api.get(`/api/tasks?canvas_id=${canvasId}`)
        const done = (r.tasks || []).filter((t: any) => t.status === 'done' && t.file_id)
        if (!tasksInited.current) {
          for (const t of done) seenDoneTasks.current.add(t.id)
          tasksInited.current = true
        } else {
          for (const t of done) {
            if (!seenDoneTasks.current.has(t.id)) {
              seenDoneTasks.current.add(t.id)
              const cost = 1
              setToast(`视频生成完成：${t.result?.account_id || '豆包账号'} 消耗 1 次额度（每天 3 次）`)
              setTimeout(() => setToast(''), 6000)
            }
          }
        }
      } catch { /* ignore */ }
      if (!stop) setTimeout(tick, 3000)
    }
    tick()
    return () => { stop = true }
  }, [canvasId])

  // -- 子组件事件：内容更新 / 删除 --
  useEffect(() => {
    const onUpdate = (e: Event) => {
      const { id, patch } = (e as CustomEvent).detail
      setNodes((nds) => nds.map((n) => (n.id === id ? { ...n, data: { ...n.data, ...patch } } : n)))
      /* 生成任务期间的流光（用户 2026-10-18）：
       *   「生成视频和生成图片的时候出现粒子效果，成功生成后结束粒子效果」
       * 判据：节点进入 `genBusy`/`pendingTask` → 开流光；
       *       一旦 patch 里带上 fileId（生成完成落库）→ 停。 */
      const isGenerating = patch && (patch.genBusy === true || patch.pendingTask != null)
      const hasResult = patch && (patch.fileId != null || patch.history != null)
      const inIds = rf.getEdges().filter((x) => x.target === id).map((x) => x.id)
      if (hasResult) stopFlowAll(inIds)
      else if (isGenerating) startFlowAll(inIds)
    }
    /* 真正执行删除（不再二次确认）。
       ⚠️ 删组的递归子节点也走这里，靠 `skipConfirm` 跳过确认 —— 否则删一个组
          会连着弹好几个「确定删除」。 */
    const removeNode = (id: string) => {
      /* 删组 = 连组内节点一起删。否则子节点的 parentId 指向一个已经不存在的父节点：
         本页看着没事（React Flow 只是拿不到容器），一旦落库再刷新就会错位/报错。
         先递归收集子孙，再逐个走同一条删除通道（含墓碑与连线清理）。 */
      const all = rf.getNodes()
      const kids: string[] = []
      const walk = (pid: string) => all.forEach((n) => {
        if (n.parentId === pid) { kids.push(n.id); walk(n.id) }
      })
      walk(id)
      kids.forEach((k) => window.dispatchEvent(
        new CustomEvent('node:delete', { detail: { id: k, skipConfirm: true } })))
      deletedNodeIdsRef.current.add(id)
      // ① 立刻直接删后端这一行：独立、幂等，不依赖全量图保存那条链路。
      //    （防抖 + 全量 PUT 只要漏一次，节点就会复活）
      void api.del(`/api/canvases/${canvasId}/nodes/${id}`).catch(() => { /* 由 ② 兜底 */ })
      // ② 同时立刻落一份全量图（清连线、更新墓碑），同样跳过 800ms 防抖
      window.setTimeout(() => { void saveNowRef.current() }, 0)
      setNodes((nds) => nds.filter((n) => n.id !== id))
      setEdges((eds) => {
        const removed = eds.filter((e) => e.source === id || e.target === id)
        for (const e of removed) deletedEdgeIdsRef.current.add(e.id)
        return eds.filter((e) => e.source !== id && e.target !== id)
      })
    }

    /* 删除入口（工具栏按钮 / Delete 键 / 右键菜单都派发到这里）：
       **只有「节点里已经有生成内容」时才弹确认**（用户 2026-10-25 给的截图）——
       空节点本来就是随手加的，删掉还要点一下太烦。
       detail 兼容两种形态：老调用方传字符串 id，删组传 { id, skipConfirm }。 */
    const onDelete = (e: Event) => {
      const detail = (e as CustomEvent).detail as string | { id?: string; skipConfirm?: boolean }
      const id = typeof detail === 'string' ? detail : detail?.id
      const skipConfirm = typeof detail === 'object' && !!detail?.skipConfirm
      if (!id) return
      const n = rf.getNode(id)
      const data = (n?.data || {}) as Record<string, any>
      const hasContent = !!(
        data.fileId
        || String(data.content || '').trim()
        || (data.meta?.scriptRows?.length ?? 0) > 0
        || (data.meta?.imageHistory?.length ?? 0) > 0
        || (Array.isArray(data.history) && data.history.length > 0)
      )
      if (hasContent && !skipConfirm) {
        askConfirm.confirm({
          title: '删除节点',
          message: '该节点包含已生成的内容，删除后可通过 Ctrl+Z 撤销。确定删除？',
          cancelText: '取消',
          okText: '确定删除',
          onOk: () => removeNode(id),
        })
        return
      }
      removeNode(id)
    }
    // 聚焦某个节点：双击参考图缩略图 / 双击节点卡片时用
    //（用户要求「双击节点聚焦后应该居中显示」）。
    // ⚠️⚠️ **必须用 `positionAbsolute`（绝对坐标），不能用 `position`**：
    //    组内子节点（parentId 存在）的 `position` 是**相对父节点**的坐标，
    //    直接拿来算中心会得到一个很小的错值 → 节点根本不在视口中间（用户 2026-10-22 报）。
    // ⚠️ 缩放**保持当前**（用户确认），不改成固定 200%。
    const onFocusNode = (e: Event) => {
      const nid = (e as CustomEvent).detail?.id
      if (!nid) return
      const n = rf.getNode(nid)
      if (!n) return
      /* ⚠️⚠️ **中心点必须用 DOM 实际矩形算**（用户 2026-10-25：
         「文本节点双击后还是偏」——实测偏 55px）。
         原因：`measured.height` 可能是**旧值**。文本节点空态高 320、进过编辑态变 210，
         React Flow 的 measured 在切换瞬间还没更新 → 用 210 算中心 → (320-210)/2 = 55px 偏移。
         ✅ 改成读该节点的真实屏幕矩形，再用 screenToFlowPosition 换成画布坐标，
            完全不受 measured / positionAbsolute 的陈旧值影响。 */
      const el = document.querySelector(
        `.react-flow__node[data-id="${nid}"]`) as HTMLElement | null
      let cx: number
      let cy: number
      if (el) {
        const r = el.getBoundingClientRect()
        const c = rf.screenToFlowPosition({
          x: r.left + r.width / 2, y: r.top + r.height / 2,
        })
        cx = c.x; cy = c.y
      } else {
        /* DOM 拿不到（极端情况）→ 退回原来的算法 */
        const w = (n.measured?.width ?? (n.data as { width?: number } | undefined)?.width) || 320
        const h = (n.measured?.height ?? (n.data as { height?: number } | undefined)?.height) || 320
        const parent = n.parentId ? rf.getNode(n.parentId) : null
        const abs = (n as unknown as { positionAbsolute?: { x: number; y: number } }).positionAbsolute
          || { x: (parent?.position.x || 0) + n.position.x, y: (parent?.position.y || 0) + n.position.y }
        cx = abs.x + w / 2; cy = abs.y + h / 2
      }
      /* ⚠️ 缩放分两种（用户 2026-10-22）：
         「双击后聚焦缩放到171」+「有数据缩放到200，没数据就171」
           · 节点**有内容**（有图/有视频/文本有正文）→ **200%**
           · 节点**空**（还没生成内容）→ **171%** */
      const hasContent = !!(
        (n.data as { fileId?: string; content?: string } | undefined)?.fileId
        || ((n.data as { content?: string } | undefined)?.content || '').trim()
      )
      rf.setCenter(cx, cy, {
        zoom: hasContent ? FOCUS_ZOOM_WITH_DATA : FOCUS_ZOOM_EMPTY, duration: 400,
      })
      setNodes((nds) => nds.map((x) => (x.id === nid ? { ...x, selected: true } : x)))
    }
    // 「全能参考」面板里点文本节点 → 建立连线（引用它的内容）
    const onConnectReq = (e: Event) => {
      const { fromId, toId } = (e as CustomEvent).detail || {}
      if (!fromId || !toId || fromId === toId) return
      if (rf.getEdges().some((x) => x.source === fromId && x.target === toId)) {
        flashToast('这两个节点已经连过了')
        return
      }
      const eid = `xy-edge__${fromId}-${toId}`
      setEdges((eds) => addEdge({
        id: eid, source: fromId, target: toId,
        type: 'flow', style: { flow: true } as any,
      }, eds))
      window.setTimeout(() => playFlow(eid), 0)   // 新建连线 → 播一次流光
      flashToast('已连线')
    }
    /* 剪刀按钮点了 → 断开这条连线（FlowEdge 只派事件，删除动作在这里统一做：
       要记 deletedEdgeIds、立刻落库，与删节点的链路一致）。 */
    const onCutEdge = (e: Event) => {
      const { id } = (e as CustomEvent).detail || {}
      if (!id) return
      deletedEdgeIdsRef.current.add(id)
      setEdges((eds) => eds.filter((x) => x.id !== id))
      window.setTimeout(() => { void saveNowRef.current() }, 0)
    }
    window.addEventListener(CUT_EDGE_EVENT, onCutEdge)
    window.addEventListener('node:update', onUpdate)
    /* 生成任务 → 该节点的**入边**开/停流光（用户 2026-10-18：
       「生成视频和生成图片的时候出现粒子效果，成功生成后结束粒子效果」）。
       由图片/视频节点组件在 genBusy 变化时派发，不用在 Editor 里猜生成态。 */
    const onGenerating = (e: Event) => {
      const { id, on } = (e as CustomEvent).detail || {}
      if (!id) return
      const ids = rf.getEdges().filter((x) => x.target === id).map((x) => x.id)
      if (on) startFlowAll(ids); else stopFlowAll(ids)
    }
    window.addEventListener('node:generating', onGenerating)
    window.addEventListener('node:delete', onDelete)
    window.addEventListener('canvas:focus-node', onFocusNode)
    window.addEventListener('canvas:connect', onConnectReq)

    // 键盘 Delete / Backspace 删除选中节点（复用同一条删除链路）
    const onKey = (e: KeyboardEvent) => {
      /* ⚠️ 用户自定义了「删除」的键位后，默认的 Delete/Backspace 就不再删东西
         （否则用户改了键却还是被默认键删，配置形同虚设）。 */
      const sc = loadShortcuts()
      const delItem = sc.find((s) => s.action === 'delete')
      const delKeys = delItem?.keys || ['Del']
      const stillDefault = delKeys.length === 1
        && ['Del', 'Delete', 'Backspace'].includes(String(delKeys[0]))
      if (stillDefault) {
        if (e.key !== 'Delete' && e.key !== 'Backspace') return
      } else if (!matchShortcut(sc, 'delete', e)) {
        return
      }
      const t = e.target as HTMLElement | null
      // 正在输入框里打字时不拦截（Backspace 删字符优先）
      if (t && (t.isContentEditable
        || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))) return
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const sel = rf.getNodes().filter((n) => n.selected)
      if (sel.length === 0) return
      e.preventDefault()
      sel.forEach((n) => window.dispatchEvent(new CustomEvent('node:delete', { detail: n.id })))
      /* 删除不再弹提示条（用户 2026-10-19）；撤销 Ctrl+Z 依然可用 */
    }
    window.addEventListener('keydown', onKey)

    return () => {
      window.removeEventListener(CUT_EDGE_EVENT, onCutEdge)
      window.removeEventListener('node:update', onUpdate)
    window.removeEventListener('node:generating', onGenerating)
      window.removeEventListener('node:delete', onDelete)
      window.removeEventListener('canvas:focus-node', onFocusNode)
      window.removeEventListener('canvas:connect', onConnectReq)
      window.removeEventListener('keydown', onKey)
    }
  }, [setNodes, setEdges, rf, flashToast])

  /** extraData：新建节点时的初始数据（如特效库插入的提示词内容） */
  const addNodeAt = (type: string, pos: { x: number; y: number },
                     extraData?: Record<string, unknown>,
                     /** exact=true 时精确落在 pos、不做重叠避让（见 placement.placeAtAnchor） */
                     exact = false) => {
    // 位置是用户明确指定的（右键菜单 / 双击空白 / 从左侧栏拖入 / 视口中心）
    // → 以指定点为准原地放置：**在哪里点就在哪里生成**。
    // 只有该点被已有节点占住时才做最小挪动（见 placeAtAnchor 里的绕圈查找），
    // 不再像以前那样用 findFreeSpot 按「节点宽的 55%」步长跳到几百像素外。
    const size = DEFAULT_SIZE[type] || { w: 300, h: 180 }
    /* ⚠️⚠️ **右键/双击建节点 → 锚点先吸到网格**（用户 2026-10-25：
       「修复右键建节点的落点不在网格线上」）。
       网格吸附只在**拖动中**生效（onNodesChange 里的取整），
       右键建节点是**直接 setNodes**，不经过拖动 → 落点是鼠标的原始坐标，
       经常不在网格线上（实测 540/390 这种）。
       ✅ 这里先把锚点取整到 GRID_SIZE，再交给 placeAtAnchor 做重叠避让
          （避让步长也是 16 的倍数 → 避让后的落点同样在网格线上）。
       ⚠️ `exact=true`（「在节点下方创建节点」）**不能吸**：
          那个位置是用户特意指定的（源节点正下方 + 24px 间隙），吸了会变形。 */
    const anchor = exact ? pos : {
      x: Math.round(pos.x / GRID_SIZE) * GRID_SIZE,
      y: Math.round(pos.y / GRID_SIZE) * GRID_SIZE,
    }
    const p = placeAtAnchor(rf.getNodes(), anchor, size, rf.getZoom() || 1, exact)
    setNodes((nds) => [...nds, {
      id: `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`,
      type, position: p,
      // ⚠️ 尺寸必须**写进 data**，不能只用来算落点。
      //    以前只传了 position，`data.width/height` 是空的 → 卡片宽度靠各节点自己
      //    的 fallback、高度由内容撑 → 空视频节点根本不是 16:9（用户截图反馈）。
      //    写成 data 里，后端也会存下来，刷新后尺寸不丢。
      data: { ...emptyData(), width: size.w, height: size.h, ...(extraData || {}) },
    }])
    setMenu(null)
  }

  // 从节点拉线松手时：在松手位置创建新节点，并自动连线
  const addNodeFromConnect = (type: string) => {
    if (!connectMenu) return
    const newId = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
    // 「图片生成」且上游是图片节点：把上游图片直接带入为参考图（对齐 LibTV 的引用语义）
    const src = rf.getNodes().find((n) => n.id === connectMenu.fromNodeId)
    const meta = type === 'image' && src?.type === 'image' && src.data.fileId
      ? { refImages: [src.data.fileId as string], refImage: src.data.fileId as string }
      : {}
    // 尺寸同样写进 data（理由见 addNodeAt 里的注释）
    const size = DEFAULT_SIZE[type] || { w: 300, h: 180 }
    const newNode = {
      id: newId,
      type,
      position: { x: Math.round(connectMenu.flowX), y: Math.round(connectMenu.flowY) },
      data: { ...emptyData(), meta, width: size.w, height: size.h },
      selected: true,   // 创建后立即选中 → 节点下方的 composer 随之出现（对齐 LibTV）
    }
    setNodes((nds) => [...nds, newNode])
    /* 复用拖拽时那条「临时流光」的 id（用户 2026-10-18）：
       「松手创建节点的时候结束流光粒子效果，再次点击创建的节点又再显示粒子效果」
       → 建边后立刻 stopFlow，之后靠「点节点」再 startFlow 恢复。 */
    const edgeId = connectMenu.pendingEdgeId || `xy-edge__${connectMenu.fromNodeId}-${newId}`

    /* ⚠️⚠️⚠️ **从框选组 ⊕ 拉线建的新节点 → 与框内【每个成员】各建一条边**
       （用户 2026-10-22：「拉动框选框的⊕，相当于一次性拉框选框内的全部节点
         并新建一个节点」「显示的是框选组里面全部的节点连线，不是单单一条线」）。
       成员列表由 beginGroupLinkDrag 存进 connectMenu.groupMemberIds。 */
    if (connectMenu.groupMemberIds?.length) {
      const members = connectMenu.groupMemberIds
        .filter((id) => rf.getNodes().some((n) => n.id === id))
      if (!members.length) { setConnectMenu(null); return }
      setNodes((nds) => [...nds, newNode])
      const fromLeft = connectMenu.groupSide === 'left'
      const stamp = Date.now().toString(36)
      const fresh: Edge[] = members.map((m, k) => ({
        id: `${edgeId}-g${k}-${stamp}`,
        /* 右侧 ⊕ 起拖 → 成员是上游、新节点是下游；左侧相反 */
        source: fromLeft ? newId : m,
        target: fromLeft ? m : newId,
        type: 'flow',
        style: undefined as any,
      }))
      setEdges((eds) => [...eds, ...fresh])
      window.setTimeout(() => fresh.forEach((x) => startFlow(x.id)), 220)
      window.setTimeout(() => fresh.forEach((x) => startFlow(x.id)), 500)
      setConnectMenu(null)
      return
    }

    setEdges((eds) => [
      ...eds,
      {
        id: edgeId,
        /* ⚠️ 方向：这次是从**左端口（target）**起拖的吗？
           loose 模式下 React Flow 会把方向反转（从左端口拖 → 对方 → 当前节点），
           但「拖到空白处新建节点」这条是我们**自己建边**的 → 方向得自己翻。
           从左端口起拖 → 新节点是**上游** → source=newId, target=原节点。 */
        source: connectFromLeftRef.current ? newId : connectMenu.fromNodeId,
        target: connectFromLeftRef.current ? connectMenu.fromNodeId : newId,
        sourceHandle: connectMenu.fromHandleId,
        targetHandle: null,
        type: 'flow',
        style: undefined as any,
      },
    ])
    /* 用完即清：方向判断已完成（见上面的 source/target） */
    connectFromLeftRef.current = false
    /* ⚠️ 用户 2026-10-20：「拖拽生成节点和连接上的节点效果不一致」。
       原来这里是 `stopFlow()`（2026-08-18 的旧要求），
       而手动连两个已有节点走 onConnect → `startFlow()` →
       于是「拖出来的线是静止的、手连的线在流动」，肉眼一看就不一样。
       ✅ 统一成**都播放**。 */
    /* ⚠️ 要**延后**一点再开播：菜单点击会冒泡到 `onPaneClick`，
       那里有「点空白画布结束所有流光」（`forEach(stopFlow)`）——
       同一个点击里刚 start 的流光会被它立刻停掉，
       于是「拖出来的线是静止的、手连的线在流动」。实测点菜单后 2 秒仍无 `.cv-flow`。
       ✅ 等这一轮点击处理完再开播，并在 200ms 后补一次兜底。 */
    window.setTimeout(() => startFlow(edgeId), 220)
    setConnectMenu(null)
  }

  /** 切换某节点**入边**的流光（用户 2026-10-18）：
   *  「再次点击创建的节点又再显示粒子效果」 → 选中节点时开，
   *  「点击空白画布结束粒子效果」 → 点空白时全停。
   *  只作用于**入边**（上游 → 它），符合「信号流入当前节点」的语义。 */
  const toggleNodeFlow = useCallback((nodeId: string, on: boolean) => {
    const ids = rf.getEdges()
      .filter((e) => e.target === nodeId)
      .map((e) => e.id)
    if (on) startFlowAll(ids); else stopFlowAll(ids)
  }, [rf])

  /** 关掉「拉线松手」菜单。临时节点机制已删除，这里只收起菜单。 */
  const closeConnectMenu = () => setConnectMenu(null)

  /** 在画布上添加一个节点。
   *  落点：右键菜单打开时用菜单指针处；否则（空画布引导按钮、面板按钮）
   *  落在当前视口中心 —— 原来这里写的是 `if (!menu) return`，
   *  导致空画布那四个按钮点了完全没反应。 */
  const addNodeSimple = (type: string) => {
    if (menu) {
      addNodeAt(type, { x: menu.flowX, y: menu.flowY })
      return
    }
    const vp = rf.getViewport()
    const rect = currentViewRect(vp)
    // currentViewRect 在 DOM 未就绪时会返回 undefined，退回用视口变换算中心
    const z = vp?.zoom || 1
    const cx = rect ? rect.x + rect.w / 2 : (-(vp?.x || 0) / z) + 400
    const cy = rect ? rect.y + rect.h / 2 : (-(vp?.y || 0) / z) + 300
    addNodeAt(type, { x: cx, y: cy })
  }

  // Shift 框选菜单：批量删除（复用已有的 node:delete 逻辑：删节点+清连线+持久化）
  /** 「整理画布」里兜住「已知顺序表」之外的类型（batch-table 等），排到最后一列 */
  const REST_COL = '__rest__'
  /** 整理前的节点坐标快照（非空 = 正在等用户确认「保留 / 还原」） */
  const [layoutUndo, setLayoutUndo] = useState<Record<string, { x: number; y: number }> | null>(null)

  /** 整理画布：按「节点类型分列 + 创建时间分行」排布（用户规则）。
   *  · **列序固定**：文本 → 脚本 → 音频 → 图片 → 视频；空类型整列跳过
   *    （没有脚本节点就是 文本 → 音频 → 图片 → 视频，以此类推）。
   *    不在顺序表里的类型（如 batch-table）统一丢到最后一列，不丢节点。
   *  · **行序**：按创建时间从早到晚，最早的在上；所有列共用同一个顶边。
   *  · 整理完在按钮上方弹「是否保留此次整理结果？还原 / 保留」，
   *    选「还原」把每个节点放回整理前的位置。
   *  ⚠️ 创建时间**不能**读库里的 created_at：全量图保存走 `INSERT OR REPLACE`，
   *  每次保存都把它刷成「最后保存时间」，排出来会是乱的。节点 id 形如
   *  `n` + base36(Date.now()) + 随机尾巴 → **字典序 == 创建时间序**，且刷新后稳定。
   *  比较别用 localeCompare（对 base36 的数字/字母顺序不可靠）。 */
  const autoLayoutCanvas = useCallback(() => {
    // 间距按用户要求放宽（原来 64 / 40 看着挤）
    const COL_GAP = 140      // 列与列之间的间距
    const ROW_GAP = 80       // 行与行之间的间距
    const VIDEO_LEAD_GAP = 200 // 视频列**前面**再额外留的空档（用户要求视频节点离其它列更远）
    const TYPE_ORDER = ['text', 'script', 'audio', 'image', 'video']
    const cur = rf.getNodes().filter((n) => !n.parentId)
    if (cur.length === 0) return

    // ⚠️ 必须用 React Flow 的**实测尺寸**（measured），不能用固定值，也不能只看
    // `n.height`（那是用户手动设定的值，自适应节点多半是 undefined）。
    // 之前固定列宽 340 + 固定行高 220，用户那边图片/视频节点有 400~640 宽、
    // 文本节点有 340 高 → **列与列、行与行直接叠在一起**，看起来就是「整理没效果」。
    const wOf = (n: Node) => (n.measured?.width || n.width || 320) as number
    const hOf = (n: Node) => (n.measured?.height || n.height || 220) as number

    const byCreate = (a: Node, b: Node) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)
    const used = new Set(cur.map((n) => n.type))
    const cols = TYPE_ORDER.filter((t) => used.has(t))
    const rest = cur.filter((n) => !cols.includes(n.type)).sort(byCreate)
    if (rest.length) cols.push(REST_COL)

    const pos = new Map<string, { x: number; y: number }>()
    let x = 0
    for (const t of cols) {
      const list = (t === REST_COL ? rest : cur.filter((n) => n.type === t)).sort(byCreate)
      // 列宽取本列最宽的那个，列起点按前面各列累加 —— 窄列不会被白占地方，宽列也不会被压住
      const colW = Math.max(...list.map(wOf), 320)
      // 视频列单独再拉开一截（视频节点最高大，跟前后列贴太近看着挤）
      if (t === 'video') x += VIDEO_LEAD_GAP
      let y = 0
      for (const n of list) {
        pos.set(n.id, { x, y })
        y += hOf(n) + ROW_GAP
      }
      x += colW + COL_GAP
    }
    if (!pos.size) return

    // 整理前先存一份坐标，「还原」要用
    setLayoutUndo(Object.fromEntries(cur.map((n) => [n.id, { x: n.position.x, y: n.position.y }])))

    rf.setNodes((nds) => nds.map((n) => {
      const p = pos.get(n.id)
      return p ? { ...n, position: p } : n
    }))
    window.setTimeout(() => rf.fitView({ padding: 0.2, duration: 350 }), 80)
    const skipped = TYPE_ORDER.filter((t) => !used.has(t))
    flashToast(`已按类型分列整理 ${cur.length} 个节点`
      + (skipped.length ? `（跳过空列：${skipped.join('、')}）` : ''))
  }, [rf, flashToast])

  /** 「还原」：把节点放回上次整理前的位置 */
  const undoLayout = useCallback(() => {
    const snap = layoutUndo
    if (!snap) return
    rf.setNodes((nds) => nds.map((n) => (snap[n.id] ? { ...n, position: snap[n.id] } : n)))
    setLayoutUndo(null)
    window.setTimeout(() => rf.fitView({ padding: 0.2, duration: 350 }), 80)
    flashToast('已还原到整理前的位置')
  }, [rf, layoutUndo, flashToast])

  const deleteNodesByIds = (ids: string[]) => {
    for (const nid of ids) {
      window.dispatchEvent(new CustomEvent('node:delete', { detail: nid }))
    }
  }

  // Shift 框选菜单：把选中的节点全部汇到【同一个】新节点上（type = video | image）
  /**
   * 在指定位置弹出「框选功能菜单」。
   * 由拖拽柄（小点）松手时调用，位置就是松手的落点；anchor 是包围框右下角，
   * 用来画一条虚线指向菜单，表明菜单作用于哪个选区。
   */
  const openShiftMenuAt = (nodeIds: string[], x: number, y: number) => {
    const wrap = wrapper.current
    if (!wrap) return
    const vw = wrap.clientWidth || 9999
    const vh = wrap.clientHeight || 9999
    const menuW = 236
    const menuH = 140
    // 锚点 = 框选组右边线的中点（小圆点所在处），与 LibTV 一致
    const anchor = groupBox
      ? { x: groupBox.x + groupBox.w, y: groupBox.y + groupBox.h / 2 }
      : { x, y }
    suppressPaneClickRef.current = { x, y }
    setShiftMenu({
      x: Math.max(8, Math.min(x + 12, vw - menuW)),
      y: Math.max(8, Math.min(y + 12, vh - menuH)),
      anchor,
      nodeIds,
    })
  }


/** 取节点的**图形卡片**屏幕矩形（参考线 / 对齐吸附统一用这个口径）。
 *
 *  ⚠️ 用户 2026-10-21 的结论：「参考线对齐有时候是跟节点标题对齐的，
 *    有时候是跟节点的图形卡片对齐的，没有统一导致有时候对不齐」
 *    → 统一成**跟图形卡片对齐**。
 *
 *  背景：每个节点的标题 `.node-title` 是**绝对定位在卡片上方**的
 *  （top ≈ 卡片顶 −20px）。而 `.react-flow__node` 外框对不同节点类型包含的区域
 *  不完全一样 → 参考线有时贴在标题那一条、有时贴在卡片那一条。
 *  ✅ 统一口径：优先取 `.node-body`（真正的图形内容区，**标题一律不参与**）；
 *     没有 node-body 的（编组节点）退回 `.canvas-node`；再不行才用外框。
 */
function nodeVisualRect(el: HTMLElement): DOMRect {
  const body = el.querySelector('.node-body') as HTMLElement | null
  if (body && body.offsetHeight > 0) return body.getBoundingClientRect()
  const card = el.querySelector('.canvas-node') as HTMLElement | null
  if (card && card.offsetHeight > 0) return card.getBoundingClientRect()
  return el.getBoundingClientRect()
}

  // ── 对齐 / 自动整理（移植 BeefTV canvas-layout.ts）────────────────────
  /** 取当前参与操作的节点：有框选就用框选，否则用 React Flow 的选中集 */
  const alignTargets = useCallback((): Node[] => {
    if (selGroup && selGroup.length >= 2) {
      return nodes.filter((n) => selGroup.includes(n.id))
    }
    const picked = nodes.filter((n) => n.selected)
    return picked.length >= 2 ? picked : []
  }, [selGroup, nodes])

  /**
   * 拖动时的对齐吸附 + 参考线。
   *
   * 检测：三个参考点（左/中/右 纵、上/中/下 横），阈值 12px 内算「对齐」。
   *
   * ⚠️ 2026-10-18 用户报「对齐总是差一点点、还要手动微调」——
   *    根因是修正量被**取整到网格**（`GRID_SIZE=26`）：命中参考线后只挪整数格，
   *    剩余的几像素偏差就永远消不掉；松手时 `onNodeDragStop` 还会再对一次网格，
   *    把精确对齐整个毁掉。
   *    现在改为：**命中参考线就按精确像素位移**（不再取整），并用 `snapActiveRef`
   *    标记本次拖动已吸附 → 松手时跳过网格取整。没命中时仍走 RF 的网格吸附。
   *
   * 参考线画在节点**实际会停住的位置**：吸附生效时画目标线，没生效时画自己的边缘 ——
   * 否则会出现「线在那里、节点却差一点」的错觉。
   */
  /** 计算「拖动组」与其他节点的最佳对齐。
   *  返回的是**有符号**的精确位移（flow 坐标，不取整到网格）。 */
  /* ── 拖动对齐（参考线 + 吸附）：**整体移植 BeefTV** ────────────────────
   *  见 canvas/alignment.ts（逐行对照 tools/_ref/BeefTV 的
   *  canvas-project-domain.ts / use-canvas-selection-controller.ts）。
   *  我们原来那版拿 **DOM 矩形（屏幕坐标）**算，而节点标题是绝对定位在卡片上方的
   *  → 同一批节点里"有时对标题、有时对卡片"。
   *  BeefTV 全程用**数据坐标**（node.position + 尺寸，flow 坐标）→ 口径天然统一。
   *  三个关键差异（都按 BeefTV 原样）：
   *  ① 锚点**按位配对**（左↔左、中↔中、右↔右），我们那版是全交叉；
   *  ② 阈值随缩放换算：屏幕恒为 7px（7 / zoom）；
   *  ③ 网格吸附吸的是**偏移量**（snapCanvasOffsetToGrid），多选拖动相对位置不散。 */
  const alignCtxRef = useRef<NodeAlignmentContext | null>(null)
  const alignInitRef = useRef<Map<string, { x: number; y: number }>>(new Map())
  const alignResultRef = useRef<{
    offset: { x: number; y: number }
    guides: { vertical?: number; horizontal?: number }
  } | null>(null)
  /** 拖动中的**原始指针位移**（不含对齐修正），松手落位时用来算纯修正量 */
  const rawOffsetRef = useRef<{ x: number; y: number } | null>(null)
  const dragStartPtrRef = useRef<{ x: number; y: number } | null>(null)

  /** 节点画布尺寸（BeefTV 直接用 node.width/height；我们存在 data 里）
   *  ⚠️ 但 `data.width/height` 不可靠，实测（2026-10-21）有两类偏差会让对齐「差一点」：
   *    ① 文本节点历史上根本没存 → 为 0，组件回落成默认 320×210 → 宽差 320px；
   *    ② 根元素是 `minHeight`，内容撑高 + 边框让实际比 data 高 0.6~1.1px
   *       → 底边差那 1px，参考线画在理论底边，肉眼就是「差一点」。
   *  ✅ 所以优先用 **DOM 实测**（getBoundingClientRect ÷ zoom），
   *     拿不到（非浏览器环境/节点还没渲染）才回落 data。 */
  const domSizeOf = (id: string): { width: number; height: number } | null => {
    const host = wrapper.current
    if (!host) return null
    const el = host.querySelector(
      `.react-flow__node[data-id="${CSS.escape(id)}"] .canvas-node, ` +
      `.react-flow__node[data-id="${CSS.escape(id)}"] .group-node`) as HTMLElement | null
    if (!el) return null
    const r = el.getBoundingClientRect()
    const z = rf.getZoom() || 1
    if (!r.width || !r.height) return null
    return { width: r.width / z, height: r.height / z }
  }

  const nodeSizeOf = (n: any) => {
    const raw = { width: (n?.data?.width as number) || n?.measured?.width || 0,
      height: (n?.data?.height as number) || n?.measured?.height || 0 }
    return resolveNodeSize(raw, domSizeOf(n.id))
  }

  /** 拖动开始：建对齐上下文 + 记下初始位置（BeefTV 同款流程） */
  const beginAlign = useCallback((ids: string[]) => {
    const all = rf.getNodes()
    const init = new Map<string, { x: number; y: number }>()
    const moving: { id: string; x: number; y: number }[] = []
    for (const n of all) {
      if (!ids.includes(n.id)) continue
      init.set(n.id, { x: n.position.x, y: n.position.y })
      moving.push({ id: n.id, x: n.position.x, y: n.position.y })
    }
    alignInitRef.current = init
    alignCtxRef.current = createNodeAlignmentContext(
      all.map((n: any) => {
        const s = nodeSizeOf(n)
        return {
          id: n.id, position: n.position,
          width: s.width, height: s.height, parentId: n.parentId,
        }
      }),
      moving,
    )
    alignResultRef.current = null
    /* ⚠️⚠️ **必须重置**：rawOffsetRef 存的是「本次拖动的原始指针位移」。
       不重置的话，上一次拖动的残留会留在里面 → 松手时
       `corr = 本次 off − 上次 raw` 可能是个巨大的值 → 节点被推到极远处
       （用户 2026-10-23 报「画布没有显示内容、一键返回按钮不见了」）。*/
    rawOffsetRef.current = null
    /* ⚠️ 本次拖动还没吸过网格（松手时才知道要不要补吸，2026-10-25） */
    gridRoundedRef.current = false
  }, [rf])

  /** 拖动中：算对齐位移 + 参考线（flow 坐标 → 容器坐标） */
  const snapNodeOnDrag = useCallback((e: any, dragged: Node) => {
    const ctx = alignCtxRef.current
    const ptr = dragStartPtrRef.current
    if (!ctx || !ptr) { setSnapLines([]); return }
    const zoom = rf.getZoom() || 1
    /* ⚠️ 用**指针位移**而不是节点当前位置（BeefTV 同款）：
       React Flow 每个 pointermove 都会把位置按网格取整，拿它算偏移会差几十像素。 */
    const rawOffset = { x: (e.clientX - ptr.x) / zoom, y: (e.clientY - ptr.y) / zoom }
    const aligned = calculateNodeAlignment(ctx, rawOffset, 7 / zoom)
    alignResultRef.current = aligned
    /* ⚠️ 记住**原始指针位移**（未经对齐修正）。
       松手落位时要拿它做减法，见 finalizeDragDrop 的说明。 */
    rawOffsetRef.current = rawOffset
    const hitX = aligned.guides.vertical != null
    const hitY = aligned.guides.horizontal != null
    snapActiveRef.current = hitX || hitY
    /* ⚠️ 按轴记一份（拖动中的取整要**按轴**跳过，2026-10-25） */
    snapHitXRef.current = hitX
    snapHitYRef.current = hitY
    const vp = rf.getViewport()
    /* 参考线直接画在**目标边**上（flow → 容器坐标），精确到亚像素。 */
    if (hitX) {
      setSnapLines([{ orientation: 'v' as const, pos: aligned.guides.vertical! * zoom + vp.x, edge: 0 }])
    } else if (hitY) {
      setSnapLines([{ orientation: 'h' as const, pos: aligned.guides.horizontal! * zoom + vp.y, edge: 0 }])
    } else {
      setSnapLines([])
    }
  }, [rf])



  /** 松手后的**精确落位**（单节点拖动）。
   *
   *  ⚠️ 三个坑，别再踩：
   *  ① 拖动中读 DOM 比 React Flow 的最新位置晚一帧，逐帧修正会和网格取整互相拉扯 → 漂移；
   *  ② `onNodeDragStop` 触发时最终位置还没提交，此刻量到的是中间态；
   *  ③ 提交前 React state 与 DOM 可以差 20px 以上，用「state + 位移」算出来的落点是错的。
   *
   *  所以这里**按绝对坐标赋值**：目标边坐标（别的节点，稳定）→ flow 坐标，
   *  再减去「被拖节点哪条边命中」的偏移，直接写成节点的 position。
   *  与 state 当前是多少无关，因此不怕上面任何一个时序问题；150ms 后再校验一次兜底。
   *  多选拖动不在这里做（保持网格对齐即可）。 */
  /** 松手落位（BeefTV 同款）：用「指针位移 + 对齐修正」，可选再吸到 16px 网格。
   *  ⚠️ 网格吸附吸的是**偏移量**（snapCanvasOffsetToGrid），
   *     多选一起拖动时相对位置不会被网格打散。 */
  const finalizeDragDrop = useCallback((ids: string[]) => {
    if (!ids.length) return
    const aligned = alignResultRef.current
    const init = alignInitRef.current
    if (!aligned || !init.size) return
    const anchor = init.get(ids[0])
    if (!anchor) return
    const hitX = aligned.guides.vertical != null
    const hitY = aligned.guides.horizontal != null
    /* ⚠️⚠️ **松手时到底要不要再补一次网格修正**（2026-10-25 修「抬手后不对齐」）。
       原来的写法：自由轴一律 `snapCanvasOffsetToGrid(...)` 然后 `corr = off − raw`。
       ❌ 问题：**同一份误差被算了两遍**——
          · 拖动中已经把位置按绝对网格取整过一次（RF 当前位置已经在网格线上）；
          · 松手时又拿 (网格取整后的偏移 − 原始指针偏移) 当"修正量"再加回去，
            而这个差值本身不是 0（原始指针偏移没取整）→ 节点被推离网格线。
       ✅ 现在的规则（按轴）：
          · **命中参考线**的轴 → 用精确的 `aligned.offset`（保留 autoPan 不跳回）；
          · **自由轴** → 拖动中已经吸过网格 → **修正量 = 0**（位置本来就在网格线上）；
            只有「组容器 / 拖动中没吸过」才在松手时补吸一次。 */
    const gridOn = snapToGrid
    const rounded = gridRoundedRef.current
    const snappedX = snapCanvasOffsetToGrid(aligned.offset, anchor, BEEF_GRID).x
    const snappedY = snapCanvasOffsetToGrid(aligned.offset, anchor, BEEF_GRID).y
    /* ⚠️⚠️⚠️ **松手落位必须以「React Flow 拖完的实际位置」为基准**（用户 2026-10-22：
       「松手后跳回」—— 反复报了几轮都没解决）。

       旧写法（错）：`位置 = 拖动起点 + aligned.offset`
       其中 `aligned.offset` 是从**指针位移**算的
       （`(clientX - ptr.x) / zoom`，见 onNodeDrag）。可一旦画布发生
       **autoPan**（把组拖到画布边缘时自动平移），`clientX` 压根没变、
       节点却在画布里移动了 —— 这段平移**没被算进 offset**，
       松手时 `起点 + offset` 就等于把这段平移**抹掉** → 组跳回原位。
       （用户线索「拖到画布外就出问题」正是触发 autoPan 的那种操作。）

       ✅ 新写法：`位置 = RF 当前位置 + 修正量`
          · RF 当前位置 = 起点 + 指针位移 + autoPan（**全都算进去了**）
          · 修正量 = 只补「RF 自己没做的那部分」（参考线的精确对齐 / 组容器的网格吸附）
       · 命中参考线的轴：修正量 = aligned.offset − rawOffset（精确值，不动 autoPan）
       · 自由轴：拖动中已吸网格 → 修正量 0；没吸过 → 补一次网格修正 */
    /* ⚠️ **没有本次拖动的原始位移就直接不动位置**（安全兜底）：
       这说明拖动过程里 onNodeDrag 没跑起来（比如纯点击/极短拖动），
       此时拿不到可靠的基准，宁可保持 React Flow 已经算好的位置，
       也不能拿历史残留去算、把人推到画布外面去。*/
    if (!rawOffsetRef.current) return
    const raw = rawOffsetRef.current
    const corr = {
      x: hitX ? (aligned.offset.x - raw.x)
        : (gridOn && !rounded ? (snappedX - raw.x) : 0),
      y: hitY ? (aligned.offset.y - raw.y)
        : (gridOn && !rounded ? (snappedY - raw.y) : 0),
    }
    const idSet = new Set(ids)
    setNodes((nds: any[]) => nds.map((n: any) => {
      if (!idSet.has(n.id)) return n
      const p = { x: n.position.x + corr.x, y: n.position.y + corr.y }
      if (Math.abs(n.position.x - p.x) < 0.01 && Math.abs(n.position.y - p.y) < 0.01) return n
      return { ...n, position: p }
    }))
  }, [rf, setNodes, snapToGrid])

  /* ⚠️ 参考线的位置**不再每帧重算**（原来那条 rAF 已删）：线现在直接画在「目标边」上，
     目标边属于别的节点、拖拽期间不动，坐标在 computeSnapMatch 里一次算准。
     旧实现每帧读被拖节点自己的 rect —— 节点被网格取整时差几像素，线也跟着差，
     看起来就是「线上明明对齐了、节点还差一点」。 */

  /** 按模式对齐；无框选且仅选中 1 个时，对齐到该节点自身（即无操作） */
  const doAlign = (mode: AlignMode) => {
    const targets = alignTargets()
    if (targets.length < 2) {
      flashToast('请先选中 2 个以上节点')
      return
    }
    const next = alignCanvasNodes(targets, mode)
    if (!next.size) return
    rf.setNodes((nds) => nds.map((n) => {
      const p = next.get(n.id)
      return p ? { ...n, position: { x: Math.round(p.x), y: Math.round(p.y) } } : n
    }))
    // 只关面板/菜单，**不清选中** —— 对齐完保持选中，用户能一眼看到结果、
    // 接着再叠一次对齐（LibTV 同样保留选中）。要清选中按 Esc / 点空白。
    setAlignMenu(false)
    setShiftMenu(null)
  }


  /**
   * 自动整理：优先整理框选/选中的可移动节点；没有选中就整理全部顶层节点。
   * 规则同 BeefTV：有连线 → 拓扑层级 + 媒体泳道；无连线 → 按类型网格。
   */
  /* 特效库预设：Seedance 等模型可用的「特效模仿」提示词模板。
     点一下就把模板作为文本节点插到画布中心，用户再改词 / 配图即可。 */
  const EFFECT_PRESETS: { name: string; hint: string; prompt: string }[] = [
    { name: '镜头推进', hint: '缓慢推近', prompt: '镜头缓慢向前推进（dolly in），主体逐渐充满画面，景深变浅' },
    { name: '环绕运镜', hint: '180° 环绕', prompt: '镜头围绕主体做 180 度环绕运动（orbit shot），背景视差明显' },
    { name: '子弹时间', hint: '时间凝滞', prompt: '子弹时间效果：动作凝滞，镜头低角度缓慢环绕主体，尘埃悬浮' },
    { name: '故障艺术', hint: 'glitch', prompt: '故障艺术风格（glitch）：RGB 错位、信号噪点、画面撕裂跳动' },
    { name: '赛博霓虹', hint: '夜景霓虹', prompt: '赛博朋克夜景：霓虹反射、雨后湿地反光、高对比冷色调' },
    { name: '胶片颗粒', hint: '复古质感', prompt: '老胶片质感：轻微颗粒、暖黄褪色、边缘暗角、轻微划痕' },
    { name: '水墨晕染', hint: '国风', prompt: '水墨晕染风格：宣纸质感、墨色由浓到淡自然晕开、留白构图' },
    { name: '慢镜头', hint: '升格', prompt: '升格慢镜头（slow motion）：动作细节清晰可见，水花与发丝飘动缓慢' },
  ]

  const insertEffect = (prompt: string) => {
    const pos = rf.screenToFlowPosition({
      x: (wrapper.current?.clientWidth || 0) / 2,
      y: (wrapper.current?.clientHeight || 0) / 2,
    })
    // 直接把提示词写进新节点的数据里（addNodeAt 的 extraData），
    // 不走事件 —— 之前那个 `node:write-prompt` 事件根本没实现，插出来会是空节点。
    addNodeAt('text', { x: pos.x - 160, y: pos.y - 90 },
      { content: prompt, meta: { fromEffectLibrary: true } })
    setLibMenuOpen(false)
  }

  /* ══════════════════════════════════════════════════════════════
     节点编组（2026-10-17 新增）
     ──────────────────────────────────────────────────────────────
     基于 React Flow 的 **parentId**：子节点 position 改为「相对父容器」的坐标，
     父容器移动时 RF 自动带动全部子节点 —— 相对位置不变、连线不用动。
     不折叠：子节点照常渲染、可单独点选拖动；支持多层嵌套（组也能被塞进另一个组）。
     ══════════════════════════════════════════════════════════════ */
  const GROUP_PADDING = 28

  /** 顶层节点的绝对包围盒（已经是绝对坐标的才参与计算） */
  const topLevelBounds = (list: (Node & { measured?: any })[]) => {
    let x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity
    for (const n of list) {
      const w = n.measured?.width || (n.data as any)?.width || 320
      const h = n.measured?.height || (n.data as any)?.height || 320
      x1 = Math.min(x1, n.position.x); y1 = Math.min(y1, n.position.y)
      x2 = Math.max(x2, n.position.x + w); y2 = Math.max(y2, n.position.y + h)
    }
    return { x: x1, y: y1, w: x2 - x1, h: y2 - y1 }
  }

  /** 打组：把当前选中的顶层节点装进一个自动适配的容器 */
  const groupSelection = (ids?: string[]) => {
    const all = nodesRef.current
    const pick = ids && ids.length
      ? ids
      : all.filter((n) => n.selected && !n.parentId && n.type !== 'group').map((n) => n.id)
    const members = all.filter((n) => pick.includes(n.id) && !n.parentId)
    if (members.length < 2) { flashToast('至少选中 2 个节点才能打组'); return }
    const gid = `g${Date.now().toString(36)}${Math.random().toString(36).slice(2, 4)}`
    const b = topLevelBounds(members as any)
    /* ⚠️⚠️ **这里不要再把组坐标取整到网格**（用户 2026-10-22：「打组拖动还是会跳回去之前的位置」）。
       根因：组的 x/y 被对齐到了 **GRID_SIZE=16** 的网格点，而 React Flow 的
       `snapToGrid` 在拖动**每一帧**取整 → 组原本就在网格点上，
       拖动距离小于 8px 就会被**吸回原位**，看起来就是「跳回之前的位置」。
       （普通节点没这问题：它们的原始位置一般不在网格点上，吸附后位置是变的。）
       ✅ 改用精确值：组的位置 = 成员包围盒 - 内边距（不再取整）。
          拖动时仍然会吸附到网格（手感统一），但因为起点不在网格点，
          拖动后位置一定会变，不会被吸回原位。 */
    const gx = b.x - GROUP_PADDING
    const gy = b.y - GROUP_PADDING
    const group = {
      id: gid,
      type: 'group',
      position: { x: gx, y: gy },
      // ⚠️ 容器尺寸走 `style`，React Flow 用它决定命中区域与子节点层级
      style: { width: b.w + GROUP_PADDING * 2, height: b.h + GROUP_PADDING * 2 },
      data: { title: `编组 ${all.filter((n) => n.type === 'group').length + 1}`, colorKey: 'gray', childCount: members.length },
      selectable: true,
      draggable: true,
      className: 'canvas-group-node',   // CSS 用它隐藏连线锚点
      // ⚠️ 打组后**自动选中这个新组**：用户的流程是「点打组 → 工具栏换成组的那条」
      //   （LibTV 行为）。不选中就没有组工具条，看起来像「打组没反应」。
      selected: true,
      zIndex: 0,
    }
    setNodes((nds) => {
      const set = new Set(members.map((m) => m.id))
      const kept = nds.filter((n) => !set.has(n.id))
      const kids = nds.filter((n) => set.has(n.id)).map((m) => ({
        ...m,
        parentId: gid,
        // 关键：坐标从「画布绝对」换成「相对容器」
        position: { x: m.position.x - gx, y: m.position.y - gy },
        selected: false,
      }))
      // group 必须排在 kids 前面
      return [group as any, ...kept, ...kids] as any
    })
    // 工具条要「替换」而不是并排：新组已自动选中 → 撤掉原来的多选框。
    // ⚠️ 这里**不能调 clearSelection()**：它会把刚选中的新组也取消掉，
    // 结果组工具条永远不出现（节点栏关了、组栏也没了 = 什么都没有）。
    setSelGroup(null)
    flashToast(`已创建编组（${members.length} 个节点）`)
  }

  /** 解组：把容器打散，子节点恢复成独立顶层节点（相对坐标加回容器偏移） */
  const ungroup = (gid: string) => {
    const g = nodesRef.current.find((n) => n.id === gid) as any
    if (!g) return
    const kids = nodesRef.current.filter((n) => n.parentId === gid)
    if (!kids.length) { flashToast('这个编组是空的'); return }
    setNodes((nds) => {
      const out = nds.filter((n) => n.id !== gid).map((n) => {
        if (n.parentId !== gid) return n
        return {
          ...n,
          parentId: g.parentId,          // 若容器本身嵌在外层组里，就挂回外层
          position: { x: n.position.x + g.position.x, y: n.position.y + g.position.y },
        }
      })
      return out as any
    })
    /* ⚠️ 容器本身必须**真的删掉**，否则刷新后会自动「复组」：
       put_graph 是「只删前端明确标记删除的 id」的全量写，组容器只是从内存 nodes
       里消失、没进墓碑 → 库里那行还在 → 下次 GET 又把组读回来（用户实测：
       「打组后解除的组刷新后又会恢复回去」）。
       这里**不能**用 node:delete 事件：那条通道会级联删掉组内节点。 */
    deletedNodeIdsRef.current.add(gid)
    void api.del(`/api/canvases/${canvasId}/nodes/${gid}`).catch(() => { /* 兜底交给下面的全量保存 */ })
    window.setTimeout(() => { void saveNowRef.current() }, 0)
    flashToast(`已解组（${kids.length} 个节点恢复独立）`)
  }

  /* 组标题改名 / 换底色：GroupNode 只负责派事件，这里落库 */
  useEffect(() => {
    const onRename = (e: any) => setNodes((nds: any[]) => nds.map((n: any) =>
      n.id === e.detail.id ? { ...n, data: { ...n.data, title: e.detail.title } } : n))
    const onColor = (e: any) => setNodes((nds: any[]) => nds.map((n: any) =>
      n.id === e.detail.id ? { ...n, data: { ...n.data, colorKey: e.detail.colorKey } } : n))
    window.addEventListener('group:rename', onRename)
    window.addEventListener('group:color', onColor)
    return () => {
      window.removeEventListener('group:rename', onRename)
      window.removeEventListener('group:color', onColor)
    }
  }, [setNodes])

  const doAutoLayout = () => {
    const selected = alignTargets()
    const movable = (n: Node) => {
      const d = (n.data || {}) as { locked?: boolean; ghost?: boolean }
      /* ⚠️ **必须排除 ghost 临时节点**：它们是「从节点拉线松手、弹添加节点菜单」期间
         用来维持连线的隐形节点（`data.ghost = true`，opacity 0）。
         让它们参与排布，会把真实节点挤到很靠右的位置（用户实测「整理没变化」，
         其实是排完的位置全乱了）。 */
      if (d.ghost || String(n.id).startsWith('ghost_')) return false
      return !d.locked
    }
    const pool = selected.length >= 2
      ? selected.filter(movable)
      : nodes.filter((n) => movable(n) && !n.parentId)
    if (pool.length < 2) {
      flashToast('没有可整理的节点')
      return
    }
    // 只把参与节点之间的连线喂给布局器，避免被选中范围外的连线干扰分层
    const ids = new Set(pool.map((n) => n.id))
    const poolEdges = edges.filter((e) => ids.has(e.source) && ids.has(e.target))
    const next = layoutCanvasAuto(pool, poolEdges)
    if (!next.size) return
    // ⚠️ 先存**整理前**的位置：用户要「提示是否保留此次效果」，撤销要用它
    const before = new Map(pool.map((n) => [n.id, { x: n.position.x, y: n.position.y }]))
    rf.setNodes((nds) => nds.map((n) => {
      const p = next.get(n.id)
      return p ? { ...n, position: { x: Math.round(p.x), y: Math.round(p.y) } } : n
    }))
    setAlignMenu(false)
    setShiftMenu(null)
    flashToast(`已整理 ${pool.length} 个节点`)
    // 复用左下角那条既有的「是否保留此次整理结果？」确认条（同一个 layoutUndo 快照）
    setLayoutUndo(Object.fromEntries(before) as Record<string, { x: number; y: number }>)
  }

  /** 8 个对齐图标按钮 —— 「框选分组」的下拉面板 与「普通多选」的浮动条共用同一份定义，
   *  图标、顺序、提示语、行为只写一遍，避免两条路径各写一套最后走样。 */
  /** LibTV 框选工具条的按钮：图标 + 文字（LibTV 就是这个形态，不是纯图标） */
  /* ⚠️ 尺寸按 LibTV 参考图调大一档（用户 2026-10-21「调整功能条的大小比例」）：
     参考图里图标约 18px、文字约 15px、按钮内边距更宽；我们原来是13px/11.5px，
     整条工具条显得又小又挤。→ 图标 18px（调用处）、文字 15px、px-3 py-1.5、圆角略加大。 */
  const BarBtn = ({ icon, label, kbd, onClick }: {
    icon: ReactNode; label: string; kbd?: string; onClick: () => void
  }) => (
    <button className="nodrag flex items-center gap-2 rounded-xl px-3 py-1.5 text-[15px] text-[var(--c-fg-2)] transition hover:bg-[var(--c-hover)]"
            title={kbd ? `${label}（${kbd}）` : label}
            onClick={(e) => { e.stopPropagation(); onClick() }}>
      <span className="shrink-0 text-[var(--c-fg-3)]">{icon}</span>
      <span className="whitespace-nowrap">{label}</span>
    </button>
  )

  const alignIconButtons = ALIGN_ITEMS.map((it) => (
    <button key={it.mode} className="node-toolbar-btn" title={it.title}
            onClick={(e) => { e.stopPropagation(); doAlign(it.mode) }}>
      {it.icon}
    </button>
  ))

  /** 一组节点在画布容器里的屏幕包围盒（向外扩 pad）。框选分组与普通多选共用同一套测量，
   *  免得两处各写一遍 DOM 查询 —— 后面改一处漏一处。返回 null 表示节点还没渲染出来。 */
  const measureNodes = useCallback((ids: string[], pad: number) => {
    const wrap = wrapper.current
    if (!wrap || !ids.length) return null
    const rect = wrap.getBoundingClientRect()
    let x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity
    for (const id of ids) {
      const el = document.querySelector(`.react-flow__node[data-id="${id}"]`) as HTMLElement | null
      if (!el) continue
      const r = el.getBoundingClientRect()
      x1 = Math.min(x1, r.left); y1 = Math.min(y1, r.top)
      x2 = Math.max(x2, r.right); y2 = Math.max(y2, r.bottom)
    }
    if (!isFinite(x1)) return null
    return {
      x: x1 - rect.left - pad,
      y: y1 - rect.top - pad,
      w: (x2 - x1) + pad * 2,
      h: (y2 - y1) + pad * 2,
    }
  }, [])

  /* 框选框 / 顶部工具条的**实时位置**：rAF 每帧直接读节点真实 rect 写 DOM style，
     不走 React state。
     ⚠️ 为什么不用 state：state 更新要等 React 重新渲染，拖节点和缩放画布时
     框会明显滞后 —— 用户报「框跟不上鼠标」「缩放不跟框」「一闪一闪有拖影」。
     （state 版 groupBox 仍保留，低频更新，只用于点击命中判断与菜单定位。） */
  const groupBoxRef = useRef<HTMLDivElement>(null)
  const groupBarRef = useRef<HTMLDivElement>(null)
  /* 左右两个 ⊕ 拖动手柄（LibTV 形态，用户 2026-10-21 给图并澄清：
     「一次性拖动组内的所有节点」）。
     ⚠️ 位置由上面 place() 的 rAF 与框一起定位（同为容器坐标，天然对齐）。*/
  /* 拖动整组的边框热区（与框同步定位，见 place()）*/
  const groupDragBandRef = useRef<HTMLDivElement>(null)
  /* 框选组两侧的 ⊕（**自绘按钮**，不是 React Flow 的 Handle）。
     ⚠️ 为什么不用 RF 的 Handle：虚拟节点 + Handle 那套踩了十几轮都没稳定
        （handleBounds 不刷新、层级被选中节点盖住、connectionRadius 抢起点…），
        而且改它需要往画布注入虚拟节点，会波及所有节点的渲染/保存。
     ✅ 自绘：绝对定位的两个按钮，指针事件我们自己处理 → 完全可控、零副作用。 */
  const groupLinkLRef = useRef<HTMLDivElement>(null)
  const groupLinkRRef = useRef<HTMLDivElement>(null)

  /** 按住 ⊕ → **一次性拖动组内全部节点**（不用先打组）。
   *  要点：
   *  ① 用**指针位移**驱动，不读节点当前位置（RF 会按网格取整，读它会累积误差）；
   *  ② 按下瞬间给每个节点拍位置快照，全组加**同一个**位移 → 组内相对位置不变；
   *  ③ 位移按 GRID_SIZE 取整（与拖单个节点的手感一致），全组用同一个值；
   *  ④ 拖动中把整组设为 selected，连线高亮/参考线才会跟着更新。*/
  const beginGroupGripDrag = useCallback((e: React.PointerEvent) => {
    e.preventDefault()
    e.stopPropagation()
    const ids = (selGroup || []).filter((id) => nodesRef.current.some((n) => n.id === id))
    if (!ids.length) return
    const zoom = rf.getZoom() || 1
    const startX = e.clientX
    const startY = e.clientY
    const base = new Map<string, { x: number; y: number }>()
    for (const n of rf.getNodes()) {
      if (ids.includes(n.id)) base.set(n.id, { x: n.position.x, y: n.position.y })
    }
    if (!base.size) return
    rf.setNodes((nds: any[]) => nds.map((n) =>
      ids.includes(n.id) ? { ...n, selected: true } : n))
    setGesturing(true)
    document.querySelector('.react-flow')?.classList.add('canvas-interacting')

    const onMove = (ev: PointerEvent) => {
      const dx = (ev.clientX - startX) / zoom
      const dy = (ev.clientY - startY) / zoom
      const ox = snapToGrid ? Math.round(dx / GRID_SIZE) * GRID_SIZE : dx
      const oy = snapToGrid ? Math.round(dy / GRID_SIZE) * GRID_SIZE : dy
      rf.setNodes((nds: any[]) => nds.map((n) => {
        const b = base.get(n.id)
        return b ? { ...n, position: { x: b.x + ox, y: b.y + oy } } : n
      }))
    }
    const onUp = () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onUp)
      setGesturing(false)
      document.querySelector('.react-flow')?.classList.remove('canvas-interacting')
      /* 位置写进了 RF 实例 → 同步回 React state，否则下一次 setNodes 会用旧值盖回去 */
      const pos = new Map(rf.getNodes().map((n) => [n.id, n.position]))
      setNodes((nds: any[]) => nds.map((n) => {
        const p = pos.get(n.id)
        return p ? { ...n, position: { x: p.x, y: p.y } } : n
      }))
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onUp)
  }, [selGroup, rf, setNodes, snapToGrid])

  /* ⚠️⚠️⚠️ **框选组两侧 ⊕ 的连线手势**（用户 2026-10-22 的核心诉求）：
     「拉动框选框的⊕，相当于一次性拉框选框内的全部节点并新建一个节点」
     「显示的是框选组里面全部的节点连线，不是单单一条线」。

     ✅ 完全自绘、不走 React Flow 的 Handle：
        拖拽中 → 为**每个成员节点**各画一条流光线（视觉上整组一起被拉起）；
        松手在空白 → 弹「添加节点」菜单（带成员列表）→ 建节点时为每个成员各建一条边；
        松手在节点上 → 直接为每个成员各建一条边连到那个节点。

     ⚠️ 为什么不用 Handle 方案（踩了十几轮）：
        · 虚拟节点的 handleBounds 依赖 ResizeObserver，动态挂载时不可靠；
        · 选中的组内节点会被 RF 自动抬到虚拟节点之上，抢走命中；
        · connectionRadius 会挑「最近的 Handle」，而组内节点就在旁边。
        自绘按钮没有任何这些耦合。 */
  const beginGroupLinkDrag = useCallback((e: PointerEvent, side: 'left' | 'right') => {
    /* ⚠️⚠️ 调用方是**原生** pointerdown 监听器（见下面的 useEffect），
       已在那里做了 preventDefault + stopPropagation。
       为什么必须原生：React 的 e.stopPropagation() 拦不住 React Flow 挂在
       `.react-flow__pane` 上的**原生**监听器 → 按下时 pane 就开始清除选区
       → 框选组当场消失（用户 2026-10-22：「长按⊕ 直接结束框选了」）。 */
    const ids = (selGroup || []).filter((id) => nodesRef.current.some((n) => n.id === id))
    const rect = wrapper.current?.getBoundingClientRect()
    if (!ids.length || !rect) return
    document.querySelector('.react-flow')?.classList.add('canvas-interacting')
    /* 吞掉这次「按下-松开」后紧跟的 pane click（否则框选被结束） */
    groupLinkClickRef.current = true
    window.setTimeout(() => { groupLinkClickRef.current = false }, 600)
    const mk = (cx: number, cy: number) => ({
      fromNodeId: ids[0], pointX: cx - rect.left, pointY: cy - rect.top, side,
      groupMemberIds: ids,
    })
    setDragFlow(mk(e.clientX, e.clientY))
    const onMove = (ev: PointerEvent) => setDragFlow(mk(ev.clientX, ev.clientY))
    const finish = (ev: PointerEvent) => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', finish)
      window.removeEventListener('pointercancel', finish as any)
      setDragFlow(null)
      document.querySelector('.react-flow')?.classList.remove('canvas-interacting')

      /* 落点是不是某个真实节点？（自绘按钮不是节点，所以只要命中 .react-flow__node 就是目标节点） */
      const el = document.elementFromPoint(ev.clientX, ev.clientY) as HTMLElement | null
      const targetId = el?.closest?.('.react-flow__node')?.getAttribute('data-id') || null
      const hitReal = targetId && ids.includes(targetId) === false

      if (hitReal) {
        /* 落到节点上 → 每个成员各建一条边 */
        const fromLeft = side === 'left'
        const stamp = Date.now().toString(36)
        const fresh: Edge[] = ids.map((m, k) => ({
          id: `xy-edge__grp-${m}-${targetId}-${stamp}-${k}`,
          source: fromLeft ? targetId! : m,
          target: fromLeft ? m : targetId!,
          type: 'flow',
          style: undefined as any,
        }))
        setEdges((eds) => [...eds, ...fresh])
        window.setTimeout(() => fresh.forEach((x) => startFlow(x.id)), 220)
        return
      }

      /* 落到空白 → 弹「添加节点」菜单；成员列表带进 connectMenu，
         建节点时 addNodeFromConnect 会为每个成员各建一条边 */
      const pos = rf.screenToFlowPosition({ x: ev.clientX, y: ev.clientY })
      setConnectMenu({
        x: ev.clientX - rect.left, y: ev.clientY - rect.top,
        flowX: pos.x, flowY: pos.y,
        pointX: ev.clientX - rect.left, pointY: ev.clientY - rect.top,
        fromNodeId: ids[0], fromHandleId: null, side,
        stage: 'plus',
        groupMemberIds: ids, groupSide: side,
      })
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', finish)
    window.addEventListener('pointercancel', finish as any)
  }, [selGroup, rf, setEdges, setConnectMenu, startFlow])


  /* 左右两个 ⊕ 拖动手柄（LibTV 形态，用户 2026-10-21给图：
     「两侧出现＋号可拖动，这个加号可以直接快速拖动组内的全部节点，不打组也是一样的效果」）。
     ⚠️ 位置**跟着框走**，所以和框共用同一个 rAF（place 里一起定位），
     不另开 state —— 否则拖动/缩放时手柄会落后于框（用户报「框跟不上」的老问题）。*/
  /* ⚠️ 必须 useLayoutEffect：首帧的 rAF 要在**浏览器绘制之前**把位置写进去，
     否则工具条会先闪一下左上角 0,0 再跳到位。
     ⚠️ rAF 只在视口真的在动（viewMoving）时才挂：静止时每帧测量 + 写 scale 样式会让
     缩放后的浮条被反复重绘，用户看到的就是「胶囊背景在闪、文字不闪」。 */
  useLayoutEffect(() => {
    if (!selGroup || !selGroup.length) return
    const place = () => {
      const b = measureNodes(selGroup, 12)
      if (!b) return
      const el = groupBoxRef.current
      if (el) {
        el.style.left = `${b.x - 8}px`
        el.style.top = `${b.y - 8}px`
        el.style.width = `${b.w + 16}px`
        el.style.height = `${b.h + 16}px`
      }
      /* 两侧 ⊕：**框外 34px、垂直居中**（比组内节点自己的 ⊕ 更外，不会重叠）。
         用 margin 居中（-13px），与 rAF 只写 left/top 的方式配合，互不覆盖。 */
      const placeDot = (el: HTMLDivElement | null, cx: number) => {
        if (!el) return
        el.style.left = `${cx}px`
        el.style.top = `${b.y + b.h / 2}px`
      }
      placeDot(groupLinkLRef.current, b.x - 34)
      placeDot(groupLinkRRef.current, b.x + b.w + 34)

      /* 拖动热区：贴在虚线框外沿（宽度由 CSS，这里给 left/top/宽高）*/
      const band = groupDragBandRef.current
      if (band) {
        /* 上边条：左右各内缩 46px，把 ⊕ 的圆让出来（否则热区会挡住连线手势） */
        band.style.left = `${b.x + 28}px`
        band.style.width = `${Math.max(0, b.w - 4)}px`
        band.style.top = `${b.y - 18}px`
      }
      // 工具条：尺寸与位置一起按 zoom 缩放（用户 2026-10-17「不跟缩放」）
      placeZoomBar(groupBarRef.current, b, rf.getZoom(), {
        gap: 8, align: 'center', vw: wrapper.current?.clientWidth,
      })
    }
    place()                       // 先摆一次（React 提交后、绘制前）
    /* ⚠️⚠️ 补两帧重试（实测踩到的）：`place()` 跑在 useLayoutEffect 里，
       此时 `measureNodes` 量的是**上一次渲染**的节点位置 ——
       框选刚结束的那一帧，选中区/框的 DOM 还没落位 → `b` 为 null → 直接 return，
       框与 ⊕ 手柄就一直停在左上角（实测两个 ⊕ 叠在 -13,937，压根拖不动）。
       rAF 补两帧即可（第二帧 DOM 一定就绪）。静止时也要补 —— 静止才最需要定位。 */
    let raf = 0
    raf = requestAnimationFrame(() => {
      place()
      raf = requestAnimationFrame(place)
    })
    if (viewMoving) {
      const tick = () => { place(); raf = requestAnimationFrame(tick) }
      raf = requestAnimationFrame(tick)
    }
    return () => cancelAnimationFrame(raf)
  }, [selGroup, measureNodes, rf, viewMoving, groupBox])





  // 框选出的节点群 → 计算包围框（屏幕坐标）。节点移动 / 视口变化时自动跟随。
  useEffect(() => {
    if (!selGroup || !selGroup.length) { setGroupBox(null); return }
    // 已经被删掉的节点从分组里剔除
    const alive = selGroup.filter((id) => nodes.some((n) => n.id === id))
    if (alive.length !== selGroup.length) {
      setSelGroup(alive.length ? alive : null)
      return
    }
    // 虚线框比节点包围盒向外扩展 12px（对齐 LibTV：框与节点之间留一圈空白）
    setGroupBox(measureNodes(alive, 12))
  }, [selGroup, nodes, viewportTick, measureNodes])

  // ── 普通多选（Ctrl/⌘ 逐个点选）────────────────────────────────────────
  // 框选分组（selGroup）有自己的「大节点」外观（虚线框 + 拖拽柄 + 拖出来的功能菜单），
  // 这里只负责「没有分组、但有 ≥2 个 selected」的那条路径 —— 这条路径以前**完全没有 UI**，
  // 对齐功能只在框选时够得着，Ctrl 多选就只能干看着。
  /* ⚠️⚠️ **拖动/连线顺带产生的多选要挡掉**（用户 2026-10-20：
     「没打组出现了一个功能条不知道哪里来的，我拖拽文本节点和音频节点连线在一起出现的」）。

     复现路径：先选中音频节点 → 按住 **Shift** 把文本节点拖到它身上
     → React Flow 把拖动的节点**加选**进来 → 变成 2 个 selected
     → 「普通多选」工具条（保存到资产/创建副本/打组/下载/添加到 Chat/创建为 Skill）弹出来。

     ✅ 两道处理：
       ① 手势进行中（拖节点 / 拉连线）**一律不弹**（gestureRef）；
       ② 手势结束时，如果**手势前不是多选、手势后变成多选**，
          认为是"顺带"的 → 把多出来的选中取消掉，只留被操作的那个节点。
          （用户真的 Ctrl 多选了再拖 → 手势前就是多选 → 不动，工具条照常保留） */
  const gestureRef = useRef<{ ids: string[]; kind: 'drag' | 'connect' } | null>(null)
  /* 当前**牵线的那个节点**（拖线的起点）—— 它不倾斜（用户 2026-10-21） */
  const dragFromIdRef = useRef<string | null>(null)
  /* 本次连线是不是从**左端口（target）**起拖的（loose 模式下方向会反转） */
  const connectFromLeftRef = useRef(false)
  const [gesturing, setGesturing] = useState(false)
  /* ⚠️⚠️ 快照必须取在 **mousedown（捕获阶段）**！
     React Flow 的「加选」是在 mousedown **之后**才发生的 ——
     Shift+拖动节点时：mousedown → 加选（选区变成 2 个）→ 才开始拖。
     如果等到 onNodeDragStart 才取快照，拿到的是**已经加选后**的 2 个
     → 误判成"用户本来就多选了" → 不还原 → 工具条照弹（实测踩到）。
     ✅ 捕获阶段监听（capture=true）跑在 React Flow 之前，拿到的是手势前的真实选区。 */
  /* 「多选」是不是**用户故意点出来的**（Ctrl/Shift + 单击）？
     ⚠️ React Flow v12 里 **Shift+拖动节点 = 选择手势**（节点根本不会移动，
        onNodeDragStart 也不会触发）→ 用户的"我明明在拖节点，怎么弹出功能条"就是这么来的。
     ✅ 所以判据不能用"节点有没有移动"，要用**指针有没有移动**：
        位移 ≤ 4px = 点击（Ctrl/Shift 点了 → 故意多选 → 显示工具条）
        位移 > 4px = 拖拽手势（→ 顺带多选 → 不显示） */
  const [multiByIntent, setMultiByIntent] = useState(false)
  /* 本次选择手势的起点是否落在节点上（由 onSelectionStart 填） */
  const selStartOnNodeRef = useRef(false)
  /** 手势结束后的收尾：还原"顺带"的多选。
   *  keepIds = 这次手势真正"操作"的节点（拖拽=被拖的；连线=被指向的），
   *  其它被顺带选中的 → 取消。 */
  const settleGesture = (keepIds: string[]) => {
    const g = gestureRef.current
    gestureRef.current = null
    setGesturing(false)
    if (!g) return
    const now = rf.getNodes().filter((n) => n.selected).map((n) => n.id)
    if (g.ids.length >= 2) return          // 手势前就是多选 → 尊重用户
    if (now.length < 2) return             // 没变成多选 → 不用管
    const keep = new Set(keepIds)
    if (!keep.size) return
    setNodes((nds) => nds.map((n) => (keep.has(n.id) ? { ...n, selected: true } : { ...n, selected: false })))
  }
  /* gesturing 复位兜底：Shift+拖动节点在 React Flow v12 里是"选择手势"，
     只会触发 onNodeDragStart、**不会**触发 onNodeDragStop →
     只在 onNodeDragStop 里复位会永远卡住（实测把后面所有用例都带崩了）。 */
  useEffect(() => {
    const onUp = () => { setGesturing(false) }
    window.addEventListener('mouseup', onUp)
    return () => window.removeEventListener('mouseup', onUp)
  }, [])
  const pickedIds = useMemo(
    () => (selGroup || gesturing || !multiByIntent
      ? [] : nodes.filter((n) => n.selected).map((n) => n.id)),
    [nodes, selGroup, gesturing, multiByIntent],
  )
  const pickedKey = pickedIds.join(',')

  useEffect(() => {
    if (!pickedKey) { setPickBox(null); return }
    const ids = pickedKey.split(',')
    // 只有 1 个节点时不给工具条 —— 单独一个节点没什么可对齐的，浮个条反而挡视线
    if (ids.length < 2) { setPickBox(null); return }
    setPickBox(measureNodes(ids, 8))
  }, [pickedKey, nodes, viewportTick, measureNodes])


  // 框选分组激活期间隐藏所有节点 composer（此时只显示分组框 + 拖拽柄，面板会盖住分组框）
  useEffect(() => {
    document.querySelector('.react-flow')?.classList.toggle('group-active', !!selGroup)
  }, [selGroup])

  const addNodeFromSelection = (type: 'video' | 'image' | 'text' | 'script', ids: string[]) => {
    const all = rf.getNodes()
    const zoom = rf.getZoom() || 1
    const selected = ids
      .map((sid) => all.find((n) => n.id === sid))
      .filter((n): n is NonNullable<typeof n> => !!n)
    if (!selected.length) return
    const size = DEFAULT_SIZE[type] || DEFAULT_SIZE.image
    // 首选落点：紧贴选区右侧、与选区垂直居中 —— 新节点就在选中内容旁边，不要离太远
    const b = nodesBounds(selected, zoom)
    const anchor = b
      ? { x: Math.round(b.x + b.w + 56), y: Math.round(b.y + b.h / 2 - size.h / 2) }
      : { x: 200, y: 200 }
    // 该位置若被别的节点占着，自动挪到最近的空白处（不压住任何已有节点）
    // 同时优先保证新节点落在用户当前正在看的范围内，不会出现在视口外
    const pos = findFreeSpot(all, anchor, size, zoom, currentViewRect(rf.getViewport()))
    const newId = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
    // 新建【图片节点】时：把选中的图片直接作为它的参考图（面板里可再指定用哪张）
    const refs = selected
      .filter((n) => n.type === 'image' && n.data.fileId)
      .map((n) => n.data.fileId as string)
    const meta = type === 'image' && refs.length
      ? { refImages: refs, refImage: refs[0] }
      : {}
    setNodes((nds) => [...nds, {
      id: newId,
      type,
      position: pos,
      data: { ...emptyData(), meta },
    }])
    // 选中的每个节点都连到新节点上：图片节点 → 参考图；文本节点 → 提示词
    setEdges((eds) => [...eds, ...ids.map((sid) => ({
      id: `xy-edge__${sid}-${newId}`,
      source: sid,
      target: newId,
      sourceHandle: null,
      targetHandle: null,
      animated: true,
    }))])
  }

  /** 「添加节点」面板：把新节点加在**画布中心**（与左侧功能栏一致） */
  const addNodeAtCenter = (type: string) => {
    const el = wrapper.current
    const r = el?.getBoundingClientRect()
    const c = rf.screenToFlowPosition({
      x: (r?.left || 0) + (el?.clientWidth || window.innerWidth) / 2,
      y: (r?.top || 0) + (el?.clientHeight || window.innerHeight) / 2,
    })
    addNodeAt(type, { x: c.x - 120, y: c.y - 80 })
  }

  const startUpload = () => {
    if (!menu) return
    uploadPosRef.current = { x: menu.flowX, y: menu.flowY }
    uploadInputRef.current?.click()
  }

  const handleUploadFile = async (f: File) => {
    const isText = f.type.startsWith('text/') || /\.(txt|md)$/i.test(f.name)
    const newId = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`

    // 文本：直接读取内容创建文本节点，不进入文件库
    if (isText) {
      try {
        const text = await f.text()
        setNodes((nds) => [...nds, {
          id: newId,
          type: 'text',
          position: { x: uploadPosRef.current.x, y: uploadPosRef.current.y },
          selected: false,
          // fromUpload：文本节点一建出来就是「自己编写内容」那个样子（进来即可写）
          data: { ...emptyData(), content: text, title: f.name, meta: { fromUpload: true } },
        }])
        setTimeout(() => {
          setNodes((nds) => nds.map((n) => n.id === newId ? { ...n, selected: false } : n))
        }, 50)
        setToast(`上传文本成功：${f.name}`)
        setTimeout(() => setToast(''), 4000)
        setMenu(null)
      } catch (e) { alert(`上传文本失败：${(e as Error).message}`) }
      return
    }

    const kind = f.type.startsWith('video') ? 'video' : f.type.startsWith('audio') ? 'audio' : f.type.startsWith('image') ? 'image' : null
    if (!kind) { alert('仅支持上传图片/视频/音频/文本'); return }
    try {
      const r = await api.upload(f, kind)
      const type = kind === 'video' ? 'video' : kind === 'audio' ? 'audio' : 'image'
      setNodes((nds) => [...nds, {
        id: newId,
        type,
        position: { x: uploadPosRef.current.x, y: uploadPosRef.current.y },
        selected: false,
        data: { ...emptyData(), fileId: r.id, title: r.name, meta: { uploaded: true } },
      }])
      // 防止文件选择框关闭时的残余点击把新节点选中
      setTimeout(() => {
        setNodes((nds) => nds.map((n) => n.id === newId ? { ...n, selected: false } : n))
      }, 50)
      setToast(`上传成功：${r.name}`)
      setTimeout(() => setToast(''), 4000)
      window.dispatchEvent(new CustomEvent('file-library:refresh'))
      setMenu(null)
    } catch (e) { alert(`上传失败：${(e as Error).message}`) }
  }

  const addTextAction = (action: string) => {
    if (!menu) return
    addNodeAt('text', { x: menu.flowX, y: menu.flowY })
    if (action === 'music') alert('文字生音乐功能暂未实现')
    if (action === 'video') alert('已创建文本节点，可点击 ✨ 生成文生视频分镜提示词')
  }

  const addImageAction = (action: string) => {
    if (!menu) return
    addNodeAt('image', { x: menu.flowX, y: menu.flowY })
    if (action === 'hd') alert('图片高清功能暂未实现')
  }

  // -- 右键 / 双击空白处弹菜单（换算成画布坐标） --
  const openMenu = (clientX: number, clientY: number) => {
    const rect = wrapper.current!.getBoundingClientRect()
    const pos = rf.screenToFlowPosition({ x: clientX, y: clientY })
    setMenu({ x: clientX - rect.left, y: clientY - rect.top, flowX: pos.x, flowY: pos.y })
    setMenuView('root')
    setNodeSearch('')
  }

  /** 新建连线 → 触发一次流光粒子动画（用户 2026-10-18）。
   *  ⚠️ `animated:true` 是 React Flow 自带的「虚线流动」，与我们的光带粒子冲突，
   *     这里换成了 `type:'flow'` + 触发事件。 */
  const onConnect = useCallback((c: Connection) => {
    const id = `xy-edge__${c.source}-${c.target}-${Date.now().toString(36)}`
    setEdges((eds) => addEdge({ ...c, id, type: 'flow' }, eds))
    // 建边后**常驻流动**（LibTV 同款：不播一次就停）。下一帧再触发，
    // 此时边已进 state、FlowEdge 已挂载。
    window.setTimeout(() => startFlow(id), 0)
  }, [setEdges])

  // 记录 React Flow 键盘/UI 删除的节点和边，保存时告诉后端删除；未标记的一律保留
  const handleNodesChange = useCallback((changes: any[]) => {
    let removed = 0
    for (const ch of changes) {
      if (ch?.type === 'remove' && ch.id) {
        deletedNodeIdsRef.current.add(ch.id)
        removed++
      }
      // 拖动中的节点隐藏下方 composer（直接操作 DOM 类，避免拖动高频 setState）
      if (ch?.type === 'dragging' && ch.id) {
        document
          .querySelector(`.react-flow__node[data-id="${ch.id}"]`)
          ?.classList.toggle('node-dragging', !!ch.dragging)
      }
      /* ⚠️⚠️ **自己实现网格吸附**（ReactFlow 的 snapToGrid 已全局关闭）。
         为什么不用 RF 自带：它在**拖动开始那一刻**就把 snap 配置读进内部拖拽上下文，
         之后改 prop 对本次拖动无效 → 没法「拖组时临时关掉」，
         而组坐标是非网格值（成员包围盒 − 内边距），一拖就被吸回原点（用户 2026-10-22）。

         优先级（2026-10-25 修「抬手后不对齐」时细化）：
           1. **按轴**：命中参考线的那条轴跳过取整（参考线给的是精确像素，
              被网格取整就会「差一点点」）；**另一条自由轴照常吸**。
              以前是「任意一条轴命中 → 整节点都不取整」→ 自由轴停在非网格位置。
           2. 拖**组** → 原样放行，自由移动。
           3. 其余普通节点 → 按 GRID_SIZE 取整，保持「咔哒吸住」的手感。
           4. ⚠️ **网格吸附开关关着时必须真的不吸** —— 以前这里没查 snapToGrid，
              开关只改了状态、实际照吸（用户会以为「关了没用」）。 */
      if (ch?.type === 'position' && ch.position && ch.dragging) {
        const nd = nodesRef.current.find((n) => n.id === ch.id)
        if (nd && nd.type !== 'group' && snapToGrid) {
          /* 直接改写 change 里的坐标（change 是普通对象，RF 随后会读它）。
             ⚠️ 不能 `return`：这在 for 循环里，直接 return 会变成整个回调的返回。 */
          let rounded = false
          if (!snapHitXRef.current) {
            ch.position.x = Math.round(ch.position.x / GRID_SIZE) * GRID_SIZE
            rounded = true
          }
          if (!snapHitYRef.current) {
            ch.position.y = Math.round(ch.position.y / GRID_SIZE) * GRID_SIZE
            rounded = true
          }
          if (rounded) gridRoundedRef.current = true
        }
      }
      /* ⚠️⚠️ **记录当前拖的是不是组**（诊断用；吸附已在上面对非组节点自行处理）。 */
      if (ch?.type === 'dragging' && ch.id) {
        const nd = nodesRef.current.find((n) => n.id === ch.id)
        if (nd?.type === 'group') setDraggingGroup(!!ch.dragging)
        /* 拖动期间关掉视口裁剪（见 state 注释）；松手后延迟恢复，
           让 RF 先把最后一帧的位置提交完。 */
        if (ch.dragging) setDragInProgress(true)
        else window.setTimeout(() => setDragInProgress(false), 120)
      }
    }
    /* 删除不再弹提示条（用户 2026-10-19）；撤销 Ctrl+Z 依然可用 */
    if (removed) void removed

    /* ⚠️⚠️ **组内节点拖出组 → 自动脱离组**（用户 2026-10-22：「打组拖动还是会跳回去」）。
       流程：① 拖动结束那一帧记下「哪些有 parentId 的节点被拖了」；
            ② setTimeout(0) 等 RF 更新完 state → 用 positionAbsolute 判越界；
            ③ 越界 → 清 parentId + 用绝对坐标 → 变成独立节点；父组 childCount 减 1。
       ⚠️⚠️ **但「拖的是组」时必须整段跳过**：React Flow 拖动父组时会**顺带给所有子节点
       也发一份 position change**，这里若照单判定，就会把「组整体搬家」误当成
       「用户把子节点拖出去了」→ 清 parentId / 改坐标 → 位置突变。
       用户描述的「拖到画布外就出问题」很可能是这条链路（拖得越远越容易触发）。 */
    const draggingAGroup = changes.some((ch: any) => {
      if (!ch?.id) return false
      return nodesRef.current.find((n) => n.id === ch.id)?.type === 'group'
    })
    const draggedIds = draggingAGroup
      ? []
      : changes
        .filter((ch: any) => ch?.type === 'position' && ch.dragging === false && ch.id)
        .map((ch: any) => ch.id)
        .filter((id: string) => nodesRef.current.find((n) => n.id === id)?.parentId)

    onNodesChange(changes)

    if (draggedIds.length) {
      window.setTimeout(() => {
        const leave = new Map<string, { absX: number; absY: number; parentId: string }>()
        for (const id of draggedIds) {
          const n = rf.getNode(id) as any
          if (!n?.parentId) continue
          const parent = rf.getNode(n.parentId) as any
          if (!parent) continue
          const px = parent.position?.x || 0
          const py = parent.position?.y || 0
          const pw = parent.style?.width || parent.measured?.width || 0
          const ph = parent.style?.height || parent.measured?.height || 0
          const nw = n.measured?.width || n.width || 0
          const nh = n.measured?.height || n.height || 0
          const abs = n.positionAbsolute
            || { x: px + n.position.x, y: py + n.position.y }
          const M = 6   // 容差：贴边不算越界
          const out = abs.x < px - M || abs.y < py - M
            || abs.x + nw > px + pw + M || abs.y + nh > py + ph + M
          if (out) leave.set(id, { absX: abs.x, absY: abs.y, parentId: n.parentId })
        }
        if (!leave.size) return
        const lostByParent = new Map<string, number>()
        for (const v of leave.values()) lostByParent.set(v.parentId, (lostByParent.get(v.parentId) || 0) + 1)
        setNodes((nds: any[]) => nds.map((n: any) => {
          const l = leave.get(n.id)
          if (l) return { ...n, parentId: undefined, position: { x: l.absX, y: l.absY } }
          const lost = lostByParent.get(n.id)
          if (lost) {
            return { ...n, data: { ...n.data, childCount: Math.max(0, (n.data.childCount || 0) - lost) } }
          }
          return n
        }))
      }, 0)
    }
  }, [onNodesChange, flashToast, snapToGrid])
  const handleEdgesChange = useCallback((changes: any[]) => {
    for (const ch of changes) {
      if (ch?.type === 'remove' && ch.id) deletedEdgeIdsRef.current.add(ch.id)
    }
    onEdgesChange(changes)
  }, [onEdgesChange])

  // 拖拽节点时吸附对齐线（支持文本/图片/视频/音频等所有节点）

  // 从左栏拖拽添加节点
  const onDragOver = (e: React.DragEvent) => { e.preventDefault(); e.dataTransfer.dropEffect = 'move' }
  const onDrop = (e: React.DragEvent) => {
    const type = e.dataTransfer.getData('application/canvas-node')
    if (!type) return
    e.preventDefault()
    addNodeAt(type, rf.screenToFlowPosition({ x: e.clientX, y: e.clientY }))
  }

  /* 画布层（点阵 / MiniMap）颜色**从 CSS 变量读**，不再硬编码。
     之前只用 resolveTheme(theme) === 'dark' 分两支，而 libtv / oii 也都是深色，
     会被误判成浅色 → 画布点阵用了浅色主题的值，与顶栏底色断层（那条割裂的线）。
     现在读 --c-dots / --c-minimap-bg 等，三套主题自动一致。 */
  const cssVar = (name: string, fb: string) => {
    if (typeof window === 'undefined') return fb
    const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
    return v || fb
  }
  const graphColors = useMemo(() => ({
    dots: cssVar('--c-dots', '#3a3a3a'),
    mapBg: cssVar('--c-minimap-bg', '#262626'),
    mapMask: cssVar('--c-minimap-mask', 'rgba(0,0,0,.60)'),
    node: cssVar('--c-handle', '#6a6a6a'),
    nodeStroke: cssVar('--c-border-hover', '#8a8a8a'),
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [theme])

  /** 导出当前画布为 JSON —— 纯前端兜底备份，不依赖后端 */
  const exportJson = () => {
    const data = { name, canvas_id: canvasId, nodes, edges, exported_at: new Date().toISOString() }
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${(name || 'canvas').replace(/[\\/:*?"<>|]/g, '_')}.json`
    a.click()
    URL.revokeObjectURL(url)
    flashToast('已导出画布 JSON')
  }


  /** 磁性端口：鼠标靠近连线圆点时，圆点被「吸」向鼠标一小段距离；离开后回弹（对齐 LibTV 手感）。
   *  注意：正在拖动连线（connecting）时必须完全禁用 —— 否则圆点被吸走而连线起点
   *  仍固定在端口原位，视觉上就是「圆点和连线断开」。 */
  const connectingRef = useRef(false)
  /* 拖拽期间那条「临时流光」的边 id（用户 2026-10-18：拖动＋号时就出粒子）。
     onConnectStart 时生成 → 松手建节点时新边复用它 → 粒子无缝接上。 */
  const dragFlowIdRef = useRef<string | null>(null)
  /* 拖拽期实时状态：从上游节点 → 当前鼠标（容器坐标）。
     ⚠️ 必须**独立于 connectMenu**：connectMenu 是**松手后**才出现的，
     而用户要的是「按住＋号拖动时就有粒子」（实测之前拖拽期完全没渲染）。
     拖拽中用它渲染流光；松手后再由 connectMenu 接管同一根线。 */
  const [dragFlow, setDragFlow] = useState<{
    fromNodeId: string; pointX: number; pointY: number
    /** 从哪一侧起拖（左右端口）—— 决定待定连线从哪边画出来 */
    side: 'left' | 'right'
    /* 从框选组 ⊕ 起拖时：为**每个成员**各画一条流光线（用户 2026-10-22
       「相当于同时拉起框选组里面的全部⊕，显示的是全部节点的连线」）。 */
    groupMemberIds?: string[]
  } | null>(null)
  const selectingRef = useRef(false)   // 框选手势进行中（避免与按下即清互相抢状态）
  const shiftDownRef = useRef(false)   // Shift 真实按下状态（用于检测「卡住的 Shift」）
  const groupBaseRef = useRef<Record<string, { x: number; y: number }> | null>(null)  // 拖动组内节点时的起始位置
  const selGroupRef = useRef<string[]>([])
  /* 正在框选（鼠标还没松）。拖动过程中**不显示**任何功能栏 —— 用户 2026-10-17 明确：
     「长按左键 / Shift+左键 那个时候不需要显示功能栏」，松手选区定下来才出。 */
  const [marqueeDragging, setMarqueeDragging] = useState(false)
  /* ⚠️ 框选/多选手势进行中，**压制节点功能条**（用户 2026-10-21：
     「shift+左键框选节点的时候不要显示功能条」）。
     为什么用 CSS 类而不是改节点数据：一次框选会扫过几十个节点，
     走 class 切换只需 1 次 DOM 操作，不必让每个节点重渲染。
     为什么还要带 `gesturing` / `selGroup`：Shift+拖动节点在 RF v12 里也是
     选择手势（触发 onNodeDragStart 而非 onNodeDragStop），那期间同样不该出功能条；
     框选已定下 selGroup 时也不该出（此时显示的是分组工具条）。 */
  useEffect(() => {
    document.querySelector('.react-flow')
      ?.classList.toggle('suppress-node-bar', marqueeDragging || gesturing || !!selGroup)
  }, [marqueeDragging, gesturing, selGroup])
  /* 选中的**组节点**及其包围盒：组被选中时弹 LibTV 那条工具条 */
  const [selGroupNode, setSelGroupNode] = useState<any>(null)
  const [groupSelBox, setGroupSelBox] = useState<{ x: number; y: number; w: number; h: number } | null>(null)
  useEffect(() => {
    const pick = nodes.filter((n) => n.selected && n.type === 'group')
    setSelGroupNode(pick[0] || null)
    if (!pick.length) { setGroupSelBox(null); return }
    // ⚠️ 必须从 DOM 取元素再量：`pick[0]` 是 **React 节点对象**，没有
    // getBoundingClientRect —— 直接调会抛 TypeError，整页渲染崩掉（表现为
    // 「打组完全没反应 / 页面空白」）。之前就踩过这个。
    const el = document.querySelector(
      `.react-flow__node[data-id="${pick[0].id}"]`) as HTMLElement | null
    const wrap = wrapper.current
    if (!el || !wrap) { setGroupSelBox(null); return }
    const r = el.getBoundingClientRect()
    const wr = wrap.getBoundingClientRect()
    setGroupSelBox({ x: r.left - wr.left, y: r.top - wr.top, w: r.width, h: r.height })
  }, [nodes, viewportTick])

  /* 组工具条（选中组时「整组执行 / 解组 / 下载」那条）与多选工具条，同样要**跟着缩放**。
     它们的锚点来自上面那个 state（groupSelBox / pickBox），而 state 只在缩放**结束**时
     才重算 —— 滚动缩放的过程中会明显滞后。这里各挂一条 rAF，每帧用 DOM 实测包围盒
     重新摆放（与框选工具条完全同一套，见 placeZoomBar 注释）。
     ⚠️ 这些条的 JSX **不能再写 left/top**：拖节点时 React 每帧重渲染都会把 state 里
     （比实测晚一帧的）旧坐标写回 style，随后 rAF 才纠正 —— 用户看到的就是
     「拖动的时候也是轻微跟不上」。位置一律只由 rAF 写，React 不碰。 */
  const selBarRef = useRef<HTMLDivElement>(null)
  const pickBarRef = useRef<HTMLDivElement>(null)
  const selNodeId = (selGroupNode?.id as string | undefined) || ''
  useLayoutEffect(() => {
    if (!selNodeId) return
    const place = () => {
      const b = measureNodes([selNodeId], 0)
      if (b) {
        placeZoomBar(selBarRef.current, b, rf.getZoom(), {
          gap: 8, align: 'center', vw: wrapper.current?.clientWidth,
        })
      }
    }
    place()
    if (!viewMoving) return
    let raf = 0
    const tick = () => { place(); raf = requestAnimationFrame(tick) }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [selNodeId, measureNodes, rf, viewMoving])
  useLayoutEffect(() => {
    if (!pickedKey) return
    const ids = pickedKey.split(',')
    const place = () => {
      const b = measureNodes(ids, 8)
      if (b) {
        placeZoomBar(pickBarRef.current, b, rf.getZoom(), {
          gap: 8, align: 'left', vw: wrapper.current?.clientWidth,
        })
      }
    }
    place()
    if (!viewMoving) return
    let raf = 0
    const tick = () => { place(); raf = requestAnimationFrame(tick) }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [pickedKey, measureNodes, rf, viewMoving])

  /* 拖拽跟手的**兜底补写**：rAF 与 React 的提交流程未必同帧（pointermove 触发的
     setNodes 可能落在本帧 rAF 之后才 commit），只靠 rAF 时，拖节点会有半帧~一帧的
     延迟 —— 用户报「拖动的时候也是轻微跟不上」。
     useLayoutEffect 在 React 把新的节点 transform 写进 DOM **之后、绘制之前**执行，
     此刻测量拿到的一定是新位置，补写一次就等于把浮条钉在节点上，拖动零延迟。 */
  useLayoutEffect(() => {
    const vw = wrapper.current?.clientWidth
    const z = rf.getZoom()
    if (selGroup?.length) {
      const b = measureNodes(selGroup, 12)
      if (b) {
        const el = groupBoxRef.current
        if (el) {
          el.style.left = `${b.x - 8}px`
          el.style.top = `${b.y - 8}px`
          el.style.width = `${b.w + 16}px`
          el.style.height = `${b.h + 16}px`
        }
        placeZoomBar(groupBarRef.current, b, z, { gap: 8, align: 'center', vw })
      }
    }
    if (selNodeId) {
      const b = measureNodes([selNodeId], 0)
      if (b) placeZoomBar(selBarRef.current, b, z, { gap: 8, align: 'center', vw })
    }
    if (pickedKey) {
      const b = measureNodes(pickedKey.split(','), 8)
      if (b) placeZoomBar(pickBarRef.current, b, z, { gap: 8, align: 'left', vw })
    }
  }, [nodes, viewportTick, selGroup, groupBox, selNodeId, pickedKey, measureNodes, rf])
  /* 右键菜单要读的「当前选中集」。⚠️ 不能现读 `rf.getNodes().filter(n => n.selected)`：
     右键的 mousedown 会先触发 pane 的点击清理，等到 contextmenu 时 selected 已被清空 →
     永远走不到「多选菜单」分支（实测：Ctrl 选 2 个再右键，弹的是「添加节点」）。
     改由 React Flow 的 onSelectionChange 持续写入。 */
  const selIdsRef = useRef<string[]>([])
  /* ⚠️ 快捷键的 useEffect 依赖数组里放不下 groupSelection（它在后面定义，TDZ），
     于是 onKey 捕获的是**首次渲染时**的闭包 —— 里面 `nodes` 永远是空数组，
     Ctrl+G 只会弹「至少选中 2 个节点」。所以打组/解组内部一律通过这个 ref 读最新节点。 */

  // React Flow 内部用 shiftKeyPressed 决定「左键拖 = 框选还是平移」。若浏览器漏发
  // keyup（切窗、焦点跑到别处、拖拽被打断），该状态会一直为 true，之后左键拖动就变成
  // 框选 —— 表现为「画布拖不动，必须再按一下 Shift」。这里记录真实状态并在失焦时补发 keyup。
  const releaseShift = () => {
    window.dispatchEvent(new KeyboardEvent('keyup', { key: 'Shift', code: 'ShiftLeft', bubbles: true }))
  }
  useEffect(() => { selGroupRef.current = selGroup }, [selGroup])

  useEffect(() => {
    const dn = (e: KeyboardEvent) => { if (e.key === 'Shift') shiftDownRef.current = true }
    const up = (e: KeyboardEvent) => { if (e.key === 'Shift') shiftDownRef.current = false }
    // 失焦是 keyup 丢失的主要场景：此时补一个 keyup，让 React Flow 的
    // shiftKeyPressed 复位（否则之后左键拖动会一直变成框选 = 画布拖不动）
    const blur = () => {
      if (!shiftDownRef.current) return
      shiftDownRef.current = false
      releaseShift()
    }
    // 页面隐藏（切标签页/最小化）同理
    const vis = () => { if (document.hidden) blur() }
    window.addEventListener('keydown', dn, true)
    window.addEventListener('keyup', up, true)
    window.addEventListener('blur', blur)
    document.addEventListener('visibilitychange', vis)
    return () => {
      window.removeEventListener('keydown', dn, true)
      window.removeEventListener('keyup', up, true)
      window.removeEventListener('blur', blur)
      document.removeEventListener('visibilitychange', vis)
    }
  }, [])
  const onCanvasMouseMove = (e: ReactMouseEvent) => {
    if (connectingRef.current) { resetMagnet(); return }
    const handles = Array.from(wrapper.current?.querySelectorAll<HTMLElement>('.react-flow__handle') || [])
    if (!handles.length) return
    let bestEl: HTMLElement | null = null
    let bestD = Infinity
    let bdx = 0
    let bdy = 0
    for (const el of handles) {
      const r = el.getBoundingClientRect()
      const dx = e.clientX - (r.left + r.width / 2)
      const dy = e.clientY - (r.top + r.height / 2)
      const d = Math.hypot(dx, dy)
      if (d < 56 && d < bestD) { bestEl = el; bestD = d; bdx = dx; bdy = dy }
    }
    for (const el of handles) {
      if (el !== bestEl) {
        el.classList.remove('magnet')
        el.style.setProperty('--mx', '0px')
        el.style.setProperty('--my', '0px')
      }
    }
    if (!bestEl) return
    const len = Math.hypot(bdx, bdy) || 1
    const pull = Math.min(14, bestD * 0.45)  // 越近吸得越多，最多 14px
    bestEl.classList.add('magnet')
    bestEl.style.setProperty('--mx', `${((bdx / len) * pull).toFixed(1)}px`)
    bestEl.style.setProperty('--my', `${((bdy / len) * pull).toFixed(1)}px`)

    // 框选组两侧的小圆点也带磁吸（跟节点端口一致的手感），拖动中不吸
    if (stemDrag) return
    const dots = Array.from(document.querySelectorAll<HTMLElement>('[data-group-handle]'))
    let gBest: HTMLElement | null = null
    let gD = Infinity
    let gdx = 0
    let gdy = 0
    for (const el of dots) {
      const r = el.getBoundingClientRect()
      const dx = e.clientX - (r.left + r.width / 2)
      const dy = e.clientY - (r.top + r.height / 2)
      const d = Math.hypot(dx, dy)
      if (d < 34 && d < gD) { gBest = el; gD = d; gdx = dx; gdy = dy }
    }
    for (const el of dots) {
      if (el !== gBest) {
        el.classList.remove('magnet')
        el.style.setProperty('--gx', '0px')
        el.style.setProperty('--gy', '0px')
      }
    }
    if (gBest) {
      const gl = Math.hypot(gdx, gdy) || 1
      const gpull = Math.min(8, gD * 0.34)
      gBest.classList.add('magnet')
      gBest.style.setProperty('--gx', `${((gdx / gl) * gpull).toFixed(1)}px`)
      gBest.style.setProperty('--gy', `${((gdy / gl) * gpull).toFixed(1)}px`)
    }
  }
  const resetMagnet = () => {
    wrapper.current?.querySelectorAll<HTMLElement>('.react-flow__handle').forEach((el) => {
      el.classList.remove('magnet')
      el.style.setProperty('--mx', '0px')
      el.style.setProperty('--my', '0px')
    })
  }

  /** 长按/拖动节点时立刻隐藏其下方 composer（拖动开始前的“按住”阶段也要隐藏）。
   *  在画布容器上统一监听，一处覆盖所有节点类型；点 composer 内部不隐藏（否则无法输入）。
   *  另外：框选状态下点在虚线框的留白环带（框与节点之间的 12px）＝拖动整组。 */
  const groupDragRef = useRef<{ startX: number; startY: number; base: Record<string, { x: number; y: number }> } | null>(null)

  const onCanvasPointerDown = (e: ReactPointerEvent) => {
    const target = e.target as HTMLElement
    const rect = wrapper.current?.getBoundingClientRect()
    const px = e.clientX - (rect?.left || 0)
    const py = e.clientY - (rect?.top || 0)

    if (target.closest('.node-composer')) return
    // 「全能参考」面板、引擎下拉这些弹层是 **portal 挂到 body 上** 的
    //（.node-composer 有 overflow:hidden，留在节点里会被裁掉）。
    // 而 React 事件沿**组件树**冒泡、不是 DOM 树 —— 于是点弹层内部时 target
    // 既不在 .node-composer 里、也不在任何 .canvas-node 里，会一路走到下面的
    // 「按在画布空白上 → clearSelection()」分支：节点被取消选中 → composer 连同
    // 弹层一起卸载 → 表现为「弹层一点就没」，分类/素材/角色标签全都点不动。
    // 统一用 data-nodrag 放行（本项目既有约定，见 onCanvasPointerDownCapture）。
    if (target.closest('[data-nodrag]')) return
    const card = target.closest('.canvas-node, .group-node') as HTMLElement | null
    /* ⚠️ 浮在画布上的工具条 / 菜单（框选六项工具条、组工具条、右键菜单……）
       都**不在** `.canvas-node` 里。它们按下时会走到下面「按在空白上 →
       clearSelection()」分支：选中态一清，工具条当场卸载，浏览器不会再派发
       click → 用户实测「点『打组』完全没反应，只有 Ctrl+G 有用」（其实同一条
       工具条上的保存/副本/下载全都没反应，只是打组最容易暴露）。
       只要按在按钮 / data-nodrag / React Flow 的 nodrag 区内，就不做「空白清选」。 */
    if (!card && target.closest('button, [data-nodrag], .nodrag')) return
    // 按在某个「已选中的节点」上：记录所有选中节点的起始位置，
    // 随后拖动它时整组一起走（覆盖框选组与 Ctrl 多选两种来源）
    if (card) {
      const nodeId = (card.closest('[data-id]') as HTMLElement | null)?.dataset.id
      const selectedNodes = nodeId ? rf.getNodes().filter((n) => n.selected && n.id !== nodeId) : []
      if (nodeId && selectedNodes.length > 0) {
        const base: Record<string, { x: number; y: number }> = {}
        rf.getNodes().forEach((n) => { if (n.selected) base[n.id] = { ...n.position } })
        groupBaseRef.current = base
      }
    }
    if (!card) {
      // 按在画布空白上：立刻取消选中（不能等 pane click —— 框选松手后的那次
      // pane click 会被 suppressPaneClickRef 吞掉，导致要点两次才取消）
      if (!selectingRef.current) {
        clearSelection()
        // 点空白**不动** AI 对话栏（既不动它的大小也不收起它）——
        // 它只有两个状态：Dock 上的气泡按钮打开、自己的「收起」送回 Dock。
        // 以前这里派发过一个 'ds-panel-collapse'，全项目没有任何监听者，已删。
        if (minimapOpen) setMinimapOpen(false)
      }
      return
    }
    card.classList.add('node-pressing')
    const clear = () => {
      card.classList.remove('node-pressing')
      window.removeEventListener('pointerup', clear)
      window.removeEventListener('pointercancel', clear)
    }
    window.addEventListener('pointerup', clear)
    window.addEventListener('pointercancel', clear)
  }

  /** 捕获阶段：在「框选组的框内、且不在任何节点上」按下时，接管为整组拖动。
   *  必须在捕获阶段处理：React Flow 的画布平移(d3-drag)挂在 pane 上、比 React 的
   *  冒泡监听更早拿到事件，等冒泡到我们这里时平移已经开始，节点就不动了。
   *  stopPropagation 还能阻止那次平移。 */
  const onCanvasPointerDownCapture = (e: ReactPointerEvent) => {
    const target = e.target as HTMLElement

    if (target.closest('[data-group-handle]')) return      // 小圆点自己处理（拖出菜单）
    /* 组容器（.group-node）也算「节点本体」：它的内层不是 .canvas-node，
       漏掉这一条的话，点组里的空白处会被当成「点了画布空白」→ 立刻 clearSelection，
       组永远选不中 —— 用户实测「打组完后点空白画布，再点组就不恢复显示（工具条）」。 */
    if (target.closest('.canvas-node, .group-node')) return  // 节点本体交给 React Flow
    if (target.closest('.node-composer')) return           // 面板内不接管
    // 按钮（以及标了 data-nodrag 的容器）永远不接管。下面的 e.preventDefault()
    // 会取消 pointerdown，而**取消 pointerdown 之后浏览器不再派发
    // mousedown / mouseup / click**（Pointer Events 规范），按钮的 onClick
    // 就再也不会触发 —— 这类 bug 在 AI 对话栏标题栏上已经踩过一次。
    if (target.closest('button, [data-nodrag]')) return
    if (!selGroup || !groupBox) return
    const rect = wrapper.current?.getBoundingClientRect()
    if (!rect) return
    const px = e.clientX - rect.left
    const py = e.clientY - rect.top
    const inFrame = px >= groupBox.x && px <= groupBox.x + groupBox.w
      && py >= groupBox.y && py <= groupBox.y + groupBox.h
    if (!inFrame) return
    const base: Record<string, { x: number; y: number }> = {}
    rf.getNodes().forEach((n) => { if (n.selected) base[n.id] = { ...n.position } })
    if (!Object.keys(base).length) return
    groupDragRef.current = { startX: e.clientX, startY: e.clientY, base }
    window.addEventListener('pointermove', onGroupDragMove)
    window.addEventListener('pointerup', onGroupDragEnd)
    window.addEventListener('pointercancel', onGroupDragEnd)
    e.stopPropagation()
    e.preventDefault()
  }

  /** 整组拖动中：按缩放换算位移，实时移动所有选中节点。
   *  网格吸附固定开启（用户要求：不需要手动开关），且吸附的是「整组包围盒的左上角」
   *  而不是每个节点各自吸附 —— 逐个吸附会把组内节点的相对位置改掉，
   *  拖起来整组会被压扁/拉散。 */
  const onGroupDragMove = (e: PointerEvent) => {
    const g = groupDragRef.current
    if (!g) return
    const z = rf.getZoom() || 1
    let fdx = (e.clientX - g.startX) / z
    let fdy = (e.clientY - g.startY) / z
    const bs = Object.values(g.base)
    const minX = Math.min(...bs.map((b) => b.x))
    const minY = Math.min(...bs.map((b) => b.y))
    fdx = Math.round((minX + fdx) / GRID_SIZE) * GRID_SIZE - minX
    fdy = Math.round((minY + fdy) / GRID_SIZE) * GRID_SIZE - minY
    setNodes((nds) => nds.map((n) => {
      const b = g.base[n.id]
      return b ? { ...n, position: { x: Math.round(b.x + fdx), y: Math.round(b.y + fdy) } } : n
    }))
  }
  const onGroupDragEnd = (e: PointerEvent) => {
    const g = groupDragRef.current
    groupDragRef.current = null
    window.removeEventListener('pointermove', onGroupDragMove)
    window.removeEventListener('pointerup', onGroupDragEnd)
    window.removeEventListener('pointercancel', onGroupDragEnd)
    // 没怎么移动 = 只是点了一下留白 → 直接取消选中（避免要点两次）
    if (g && Math.hypot(e.clientX - g.startX, e.clientY - g.startY) < 4) clearSelection()
  }

  // -- 节点右键菜单（对齐 LibTV：评级 / 资产 / 复制 / 副本 / 删除等） --
  const [nodeCtxMenu, setNodeCtxMenu] = useState<{
    x: number; y: number; nodeId: string; nodeType: string;
    hasMedia: boolean; mediaFileId?: string; mediaName?: string;
    /* ⚠️ 右键处的**画布坐标**：粘贴落点要用（用户 2026-10-18：
       「复制的节点要在鼠标粘贴时停留的位置生成」）。
       原来只有屏幕坐标 x/y → 粘贴拿不到落点，只能粘在源位置+40。 */
    flowX?: number; flowY?: number;
  } | null>(null)

  /* ── LibTV 框选工具条的六个动作（2026-10-17）──────────────────────────
     顺序与文案照 LibTV：保存到资产 / 创建副本 / 打组 / 下载 / 添加到 Chat / 创建为 Skill */
  const duplicateNodes = (ids: string[]) => {
    const set = new Set(ids)
    const src = nodesRef.current.filter((n) => set.has(n.id))
    if (!src.length) return
    const base = topLevelBounds(src as any)
    let i = 0
    const copies = src.map((n) => {
      const c = JSON.parse(JSON.stringify(n.data ?? {}))
      return {
        id: `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}${i}`,
        type: n.type,
        position: { x: n.position.x + 48, y: n.position.y + 48 + i * 24 },
        data: c,
        selected: false,
        parentId: undefined,
      } as any
    })
    setNodes((nds: any[]) => [...nds.map((n) => ({ ...n, selected: false })), ...copies])
  }

  /** 保存到资产：把选中的媒体登记进素材库（画布上的素材本来就在库里，这里做校验 + 打开面板） */
  const saveSelectionToAssets = async (ids: string[]) => {
    const set = new Set(ids)
    const media = nodesRef.current.filter((n) => set.has(n.id) && (n.data as any)?.fileId)
    if (!media.length) { flashToast('选中的节点里没有可入库的图片 / 视频'); return }
    try {
      const r: any = await api.get('/api/files')
      const known = new Set((r.files || []).map((f: any) => f.id))
      const missing = media.filter((n) => !known.has((n.data as any).fileId))
      if (missing.length) flashToast(`${missing.length} 个素材未登记到素材库`)
      else flashToast(`${media.length} 个素材已在素材库中`)
    } catch (e: any) {
      flashToast(`素材库读取失败：${e?.message || e}`)
      return
    }
    setLibraryOpen(true)
  }

  /** 下载：媒体节点直接下原文件；文本节点导出为 .txt */
  const downloadSelection = (ids: string[]) => {
    const set = new Set(ids)
    const picked = nodesRef.current.filter((n) => set.has(n.id))
    if (!picked.length) return
    let done = 0
    for (const n of picked) {
      const d = (n.data || {}) as any
      const name = (d.title || n.type || 'node').replace(/[\\/:*?"<>|]/g, '_')
      if (d.fileId) {
        const a = document.createElement('a')
        a.href = `/api/files/${d.fileId}/raw`
        a.download = `${name}`
        a.click()
        done++
      } else if (typeof d.content === 'string' && d.content) {
        const a = document.createElement('a')
        a.href = URL.createObjectURL(new Blob([d.content], { type: 'text/plain;charset=utf-8' }))
        a.download = `${name}.txt`
        a.click()
        done++
      }
    }
    flashToast(done ? `已下载 ${done} 个文件` : '选中的节点没有可下载的内容')
  }

  /** 添加到 Chat：把选中节点作为引用塞进 AI 对话栏 */
  const addSelectionToChat = (ids: string[]) => {
    const set = new Set(ids)
    const picked = nodesRef.current.filter((n) => set.has(n.id))
    if (!picked.length) return
    const refs = picked.map((n) => {
      const d = (n.data || {}) as any
      const label = d.title || n.type
      return d.fileId
        ? `@${label} ${d.fileId}`
        : `@${label} ${String(d.content || '').slice(0, 200)}`
    })
    window.dispatchEvent(new CustomEvent('chat:add-references', { detail: { refs } }))
    setSidebarOpen(true)   // 顺手把对话栏拉出来，用户能直接看到引用
    flashToast(`已把 ${refs.length} 个节点引用发送到 AI 对话栏`)
  }

  /** 创建为 Skill：把选中节点的提示词存成一个可复用的 Skill */
  const createSkillFromSelection = async (ids: string[]) => {
    const set = new Set(ids)
    const picked = nodesRef.current.filter((n) => set.has(n.id))
    const prompt = picked
      .map((n) => String((n.data as any)?.genPrompt || (n.data as any)?.content || '').trim())
      .filter(Boolean).join('\n\n')
    if (!prompt) { flashToast('选中的节点里没有提示词内容'); return }
    const name = `编组技能 ${new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })}`
    try {
      await api.post('/api/deepseek/skill', { name, content: prompt })
      flashToast(`已创建 Skill「${name}」`)
    } catch (e: any) {
      flashToast(`创建 Skill 失败：${e?.message || e}`)
    }
  }

  /* 右键「创建副本」：在**当前选中节点的下方**创建一份**完全一样的**副本
   *（用户 2026-10-18：「创建副本，在下方创建的节点是我在当前选择的节点，
   *  在下方创建一样的节点」）。
   * 原来的 +40/+40 偏移改成了「正下方」，这样连着建几份时是一列下来，好看也好找。
   *
   * ⚠️⚠️ 落点必须按**屏幕上节点的真实底边**换算回画布坐标：
   *   · 不能用 `data.height`（实测偏 79px）
   *   · 不能用 `offsetHeight`（实测仍偏 88px）
   *   · 不能量 `.react-flow__node`（那是 React Flow 的外层包装，含选中描边/拖拽层）
   * ✅ 只有 `.canvas-node` 的 `getBoundingClientRect().bottom` 才是"用户看到的底边"。
   */
  const duplicateNode = (nodeId: string) => {
    const n = rf.getNodes().find((x) => x.id === nodeId)
    if (!n) return
    const el = document.querySelector<HTMLElement>(
      `.react-flow__node[data-id="${nodeId}"] .canvas-node`)
    const GAP = 24
    let x = n.position.x
    let y = n.position.y + ((n.data?.height as number) || 200) + GAP
    if (el) {
      const r = el.getBoundingClientRect()
      const bottomFlow = rf.screenToFlowPosition({ x: r.x + r.width / 2, y: r.bottom })
      const leftFlow = rf.screenToFlowPosition({ x: r.x, y: r.y })
      x = leftFlow.x
      y = bottomFlow.y + GAP
    }
    const nid = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
    setNodes((nds) => [
      ...nds.map((x2) => ({ ...x2, selected: false })),
      {
        id: nid, type: n.type,
        position: { x, y },
        data: JSON.parse(JSON.stringify(n.data ?? {})),
        selected: true,
      },
    ])
    flashToast('已在下方创建副本')
  }
  const deleteOneNode = (nodeId: string) => {
    // 必须走统一的 node:delete 通道：它会①记墓碑 ②立即调后端删除接口
    // ③立即落盘。之前这里自己 setNodes 过滤，既不记墓碑也不保存，
    // 后端只删"被标记删除"的节点 → 这条路径下的删除永远不生效 → 刷新就复活。
    window.dispatchEvent(new CustomEvent('node:delete', { detail: nodeId }))
    /* 删除不再弹提示条（用户 2026-10-19）；撤销 Ctrl+Z 依然可用 */
  }
  const selectAndCopy = (nodeId: string) => {
    setNodes((nds) => nds.map((n) => ({ ...n, selected: n.id === nodeId })))
    setTimeout(() => copyNodes(), 0)   // 等选中状态落进 React Flow 再复制
  }
  const copyMediaToClipboard = async (fileId: string) => {
    try {
      const blob = await (await fetch(fileRaw(fileId))).blob()
      await navigator.clipboard.write([new ClipboardItem({ [blob.type]: blob })])
    } catch {
      /* 静默失败（用户 2026-10-19：节点右键菜单的操作不要反馈提示） */
    }
  }

  /* 「当前视野没有节点」检测：画布上有节点、但当前视野一个都看不到时 → 提示条。
     触发时机：节点变化 / 平移缩放结束（viewportTick）。 */
  useEffect(() => {
    const el = wrapper.current
    if (!el) return
    const r = el.getBoundingClientRect()
    const dom = Array.from(document.querySelectorAll('.react-flow__node')) as HTMLElement[]
    if (!nodes.length) { setEmptyView(false); return }
    /* ⚠️⚠️ **画布上有节点、但视口内一个都没渲染时，同样要提示**（用户 2026-10-23：
       「画布没有显示内容，一键返回那个按钮功能不见了」）。
       旧代码把 `!dom.length` 和「画布没节点」一起判成 `setEmptyView(false)`，
       可 `dom` 为空恰恰是**最需要提示**的情况（节点全被视口裁剪卸载了），
       结果提示条永远不出现 → 用户困在空白画布、连「返回节点」都点不到 → 死循环。
       ✅ 现在：dom 为空 = 视野内没节点 = 应该提示。 */
    const visible = dom.length > 0 && dom.some((n) => {
      const b = n.getBoundingClientRect()
      return b.right > r.left && b.left < r.right && b.bottom > r.top && b.top < r.bottom
    })
    setEmptyView(!visible)
    // 又能看到节点了 → 允许下次再提示（用户可能又把画布挪走了）
    if (visible) setEmptyViewClosed(false)
  }, [nodes, viewportTick])


  /* ⚠️ 必须**每次渲染**重新赋值：这样事件里拿到的永远是最新的 nodes / 选中态。
     （放在 return 之前 = 所有动作函数都已定义完） */
  shortcutRef.current = (a: ShortcutAction) => {
    const sel = () => nodesRef.current.filter((n) => n.selected)
    switch (a) {
      case 'undo': undo(); return
      case 'redo': redo(); return
      case 'fit': rf.fitView({ padding: 0.2, maxZoom: 1 }); return
      case 'zoomIn': rf.zoomIn({ duration: 160 }); return
      case 'zoomOut': rf.zoomOut({ duration: 160 }); return
      case 'group':
        if (!sel().length) { flashToast('先选中节点再打组'); return }
        groupSelection(); return
      case 'ungroup': {
        const all = nodesRef.current
        const gs = all.filter((n) => n.selected && n.type === 'group')
        if (gs.length) { gs.forEach((g) => ungroup(g.id)); return }
        /* ⚠️ **没直接选中组容器也要能解组**（2026-10-25 QA 实测）：
           组的标题条只有 30px 高，而子节点的标题行（.node-title）是画在卡片**上方**的
           → 子标题正好压在组标题条上，点标题条经常命中的是**子节点**而不是组
           （实测：Ctrl+G 打组后点组标题条，选中的是 img-base）。
           ✅ 退一步：选中组内任意子节点时，解它所在的那个组。 */
        const pids = new Set<string>()
        all.forEach((n) => {
          if (!n.selected || !n.parentId) return
          const p = all.find((g) => g.id === n.parentId && g.type === 'group')
          if (p) pids.add(p.id)
        })
        if (pids.size) { pids.forEach((p) => ungroup(p)); return }
        flashToast('请先选中一个编组（或组内的节点）')
        return
      }
      case 'copyNode': {
        const ids = sel().map((n) => n.id)
        if (!ids.length) { flashToast('先选中节点再复制'); return }
        duplicateNodes(ids); return
      }
      case 'link': {
        const s2 = sel()
        if (s2.length !== 2) { flashToast('连线需要正好选中 2 个节点'); return }
        window.dispatchEvent(new CustomEvent('canvas:connect', {
          detail: { fromId: s2[0].id, toId: s2[1].id },
        }))
        return
      }
      case 'newNode': setAddPanelOpen(true); return
      case 'tidy': doAutoLayout(); return
      case 'move': setCanvasMode('classic'); flashToast('操作方式：移动'); return
      case 'hand': setCanvasMode('libtv'); flashToast('操作方式：抓手'); return
      case 'search':
        /* 搜索框在「添加节点」面板的标题行里 → 必须连面板一起开；
           直接 setAddPanelOpen 的话 addPanelPos 是 null → 面板被挪到 left:-9999（看不见）。
           点一下 Dock 的「+」走它自己的定位逻辑最稳。
           ⚠️ 面板自己有独立的 showSearch 状态 → 开完面板还要再点一下它的搜索按钮
           （原来只 setSearchOpen(true) 的是**右键菜单**里那个 state，面板纹丝不动）。 */
        (document.querySelector('[data-add-trigger]') as HTMLElement | null)?.click()
        window.setTimeout(() => {
          const panel = document.querySelector('[data-add-panel]')
          if (!panel) return
          const inp = panel.querySelector('input')
          if (inp) { (inp as HTMLInputElement).focus(); return }
          ;(panel.querySelector('[data-add-search]') as HTMLElement | null)?.click()
          window.setTimeout(() => {
            const i2 = document.querySelector('[data-add-panel] input') as HTMLInputElement | null
            i2?.focus()
          }, 60)
        }, 90)
        return
      case 'delete': {
        const ids = sel().map((n) => n.id)
        if (!ids.length) return
        ids.forEach((id) => window.dispatchEvent(new CustomEvent('node:delete', { detail: id })))
        return
      }
      case 'generate': {
        const btn = document.querySelector(
          '.react-flow__node.selected button.composer-send') as HTMLButtonElement | null
        if (btn && !btn.disabled) btn.click()
        else flashToast('先选中一个可生成的节点')
        return
      }
      default: return
    }
  }

  return (
    <div className="flex h-full flex-col">
      {/* 提示条（用户 2026-10-18 给的样式：圆角描边 + 大字 + 「Ctrl+Z 可恢复」）。
          ⚠️ 要点：
          · 字号放大到 15px —— 12px 在深色画布上几乎看不见，用户会以为没生效；
          · 停留 3s（原 2.2s）—— 「Ctrl+Z 可恢复」这句要读完；
          · 加入场动画，别"啪"地一下出现。 */}
      {toast && (
        /* ⚠️ z-index 必须是 **10001**（原来 10000）：放大编辑浮层也是 z-[10000]，
           而它是 portal 到 body 末尾的 → 层级比 toast 高 → toast 被浮层盖住，
           用户点了「标记 / 特效…」像"完全没反应"（用户 2026-10-22 报的）。 */
        <div className="pointer-events-none fixed left-1/2 top-16 z-[10001]
                        -translate-x-1/2 -translate-y-1
                        animate-[toastIn_.18s_ease-out]
                        rounded-2xl border border-[var(--c-border-strong)]
                        bg-[var(--c-surface)] px-6 py-3.5
                        text-[15px] font-medium tracking-wide text-[var(--c-fg)]
                        shadow-2xl backdrop-blur-sm">
          {toast}
        </div>
      )}
      {/* 保存冲突（CAS 409）：远端有更新，自动保存已暂停，让用户决定 */}
      {conflict && (
        <div className="fixed left-1/2 top-12 z-[10000] flex -translate-x-1/2 items-center gap-3
                    rounded-lg border border-[var(--c-warn)] bg-[var(--c-surface)] px-4 py-2.5
                    text-[12px] text-[var(--c-fg)] shadow-2xl">
          <span>
            这个画布在别处被更新过（服务端版本 {conflict.server}，你基于 {conflict.yours}）。
            自动保存已暂停。
          </span>
          <button className="btn !px-2 !py-1 text-[11px]"
                  onClick={() => {
                    // 重新加载远端：放弃本地改动
                    savePausedRef.current = false
                    setConflict(null)
                    window.location.reload()
                  }}>
            加载远端
          </button>
          <button className="btn btn-primary !px-2 !py-1 text-[11px]"
                  onClick={() => {
                    // 强制覆盖：本地为准。revision 还没写进 state，
                    // 这里直接用服务端版本号手动发一次，不要等 setState 生效。
                    savePausedRef.current = false
                    setConflict(null)
                    setRevision(conflict.server)
                    api.put(`/api/canvases/${canvasId}/graph`,
                            { ...buildPayload(), baseRevision: conflict.server })
                      .then(handleSaveResult)
                      .catch(handleSaveError)
                  }}>
            保留本地并覆盖
          </button>
        </div>
      )}
      <input
        ref={uploadInputRef}
        type="file"
        accept="image/*,video/*,audio/*,text/plain,text/markdown,.txt,.md"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0]
          if (f) handleUploadFile(f)
          e.target.value = ''
        }}
      />
      <div className="flex min-h-0 flex-1">
      {/* 左：功能栏（添加 / 工作流 / 资产 / 历史记录 / 教程） */}
      {railOpen && (
        <CanvasSidebar
          onAddNode={(type) => {
            const el = wrapper.current
            const r = el?.getBoundingClientRect()
            const center = rf.screenToFlowPosition({
              x: (r?.left || 0) + (el?.clientWidth || window.innerWidth) / 2,
              y: (r?.top || 0) + (el?.clientHeight || window.innerHeight) / 2,
            })
            addNodeAt(type, { x: center.x - 120, y: center.y - 80 })
          }}
          onOpenLibrary={() => setLibraryOpen(!libraryOpen)}
          onOpenLog={() => setLogOpen(!logOpen)}
          onCollapse={() => setRailOpen(false)}
        />
      )}

      {/* 素材库 / 生成历史：居中「选择图片」弹窗（用户 2026-10-18 给的 LibTV 截图）。
          ⚠️ 选好后要**真能用**：按 kind 建对应节点，落在菜单打开的位置；
             选中多个就依次排开。传 onPick 才会启用「确定」按钮。 */}
      {/* dock 白底「+」→ LibTV 的「添加节点」面板 */}
      {addPanelOpen && createPortal(
        <AddNodePanel
          style={addPanelPos
            ? (addPanelPos.side === 'right'
              ? { left: addPanelPos.left, top: addPanelPos.top, transform: 'translateY(-50%)' }
              : addPanelPos.side === 'left'
                ? { left: addPanelPos.left, right: addPanelPos.right, top: addPanelPos.top, transform: 'translateY(-50%)' }
                : addPanelPos.side === 'bottom'
                  ? { left: addPanelPos.left, top: addPanelPos.top }
                  : { left: addPanelPos.left, bottom: addPanelPos.bottom })
            : { left: -9999, bottom: 0 }}
          onClose={() => setAddPanelOpen(false)}
          sections={[
            {
              items: [
                { key: 'text', label: '文本', icon: FileText, onPick: () => addNodeAtCenter('text') },
                { key: 'image', label: '图片', icon: ImageIcon, onPick: () => addNodeAtCenter('image') },
                { key: 'video', label: '视频', icon: Film, onPick: () => addNodeAtCenter('video') },
                { key: 'audio', label: '音频', icon: Music, onPick: () => addNodeAtCenter('audio') },
                { key: 'script', label: '脚本', icon: ScrollText, arrow: true, onPick: () => addNodeAtCenter('script') },
                { key: 'batch', label: '批量创作表', icon: Table2, badge: 'NEW', badgeTone: 'blue',
                  onPick: () => addNodeAtCenter('batch-table') },
                { key: 'lib', label: '素材库', icon: Shapes, arrow: true,
                  onPick: () => { setLibraryOpen(true); setStyleLibOpen(false) } },
              ],
            },
            {
              title: '添加资源',
              items: [
                { key: 'upload', label: '上传', icon: Upload, onPick: () => startUpload() },
                { key: 'history', label: '从生成历史选择', icon: HistoryIcon, onPick: () => setHistoryOpen(true) },
              ],
            },
          ]}
        />,
        document.body,
      )}

      {/* dock 新增的四个面板（2026-10-21 按 LibTV 参考图） */}
      {/* ⚠️ 快捷键面板已改成**贴着 dock 向上展开**（用户定稿：「应该直接展开，
         而不是多出来一个按钮」）→ 渲染位置挪到 dock 栏附近，
         与素材库 / 操作方式那几个下拉同一套锚点定位。这里不再渲染居中大弹窗。 */}
      {roleOpen && <RoleLibraryModal onClose={() => setRoleOpen(false)} />}
      {historyOpen && (
        <HistoryPanel
          onClose={() => setHistoryOpen(false)}
          onInsert={(fid) => {
            addNodeAt('image', { x: 0, y: 0 }, { fileId: fid, meta: { fromHistory: true } })
            setHistoryOpen(false)
            flashToast('已插入到画布')
          }}
        />
      )}
      {guideOpen && <GuideModal onClose={() => setGuideOpen(false)} />}
      {libraryOpen && (
        <FileLibrary
          onClose={() => { setLibraryOpen(false); setLibAnchor(null) }}
          onPick={(ids, picked) => {
            if (!ids.length) return
            const base = libAnchorRef.current ?? { x: 0, y: 0 }
            picked.forEach((f, i) => {
              const kind = f.kind === 'video' ? 'video' : f.kind === 'audio' ? 'audio' : 'image'
              addNodeAt(kind, {
                x: base.x + i * (kind === 'image' ? 200 : 320),
                y: base.y + i * 30,
              }, { fileId: f.id, title: f.name, meta: { fromLibrary: true } })
            })
            flashToast(`已插入 ${ids.length} 个素材到画布`)
          }}
        />
      )}
        {styleLibOpen && (
          /* 风格库：全屏浮层（对齐 LibTV 风格广场） */
          <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/35 p-6"
               onClick={() => setStyleLibOpen(false)}>
            <div className="h-[min(86vh,900px)]" onClick={(e) => e.stopPropagation()}>
              <StyleLibrary
                onClose={() => setStyleLibOpen(false)}
                onInsert={async (style, url) => {
                  try {
                    setToast(`正在插入参考图：${style.name}…`)
                    const r = wrapper.current?.getBoundingClientRect()
                    const pos = rf.screenToFlowPosition({
                      x: (r?.left || 0) + (r?.width || window.innerWidth) / 2,
                      y: (r?.top || 0) + (r?.height || window.innerHeight) / 2,
                    })
                    uploadPosRef.current = { x: pos.x - 140, y: pos.y - 120 }

                    /* ⚠️⚠️ 「参考图鉴」的图走**服务端导入**（用户 2026-11-12：
                       「插入速度太慢，查一下什么原因导致的」）。
                       原流程是「浏览器 download 523KB PNG → 再 upload 回后端」，
                       大文件一来一回把时间全耗在传输上（实测 6~10 秒）。
                       现在只把**路径**发给后端，它直接取图落库 → 浏览器一个字节都不用搬。
                       （风格库的远程图仍走原来的 fetch+upload —— 那是外链，服务端没有缓存。） */
                    if (url.includes('/api/refs/img')) {
                      const path = decodeURIComponent((url.split('p=')[1] || ''))
                      const f = await api.post('/api/refs/import', { path, name: style.name })
                      const newId = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
                      setNodes((nds) => [...nds, {
                        id: newId,
                        type: 'image',
                        position: { x: uploadPosRef.current.x, y: uploadPosRef.current.y },
                        selected: false,
                        data: { ...emptyData(), fileId: (f as { id: string }).id,
                                title: (f as { name?: string }).name, meta: { uploaded: true } },
                      }])
                      window.dispatchEvent(new CustomEvent('file-library:refresh'))
                      setStyleLibOpen(false)
                      setToast(`已插入画布：${style.name}`)
                      setTimeout(() => setToast(''), 2500)
                      return
                    }

                    const blob = await (await fetch(url, { mode: 'cors' })).blob()
                    const file = new File([blob], `${style.id}.png`, { type: blob.type || 'image/png' })
                    await handleUploadFile(file)
                    setStyleLibOpen(false)
                    setToast(`已插入画布：${style.name}`)
                    setTimeout(() => setToast(''), 2500)
                  } catch {
                    setToast('参考图拉取失败，稍后重试（首次需要从上游下载原图）')
                    setTimeout(() => setToast(''), 3000)
                  }
                }}
              />
            </div>
          </div>
        )}      {logOpen && <LogPanel onClose={() => setLogOpen(false)} />}

      {/* 中：画布 */}
      <div className="relative min-w-0 flex-1" ref={wrapper}onContextMenu={(e) => {
             // 这里只负责拦掉浏览器自带的右键菜单；
             // 画布上的菜单统一由 <ReactFlow onPaneContextMenu> 弹，避免出现两个。
             e.preventDefault()
           }}
           /* 双击空白打开菜单：见 onCanvasPointerDownCapture（捕获阶段，
              否则会被 panOnDrag 的平移吃掉、dblclick 根本不触发） */
           onMouseDownCapture={(e) => {
             // 双击空白 = 打开菜单。
             // 关键点：1) 用 mousedown 而不是 pointerdown —— 后者的 detail 在
             //   Chrome 里不可靠（常为 0），拿不到「第几次点击」；
             // 2) 用捕获阶段 —— d3-zoom（React Flow 的平移）监听的是 mousedown，
             //   捕获先执行，才能拦下第二下点击引发的平移；
             //   一旦开始平移，浏览器就不会再派发 dblclick。
             if (e.detail === 2 && e.button === 0) {
               const t = e.target as HTMLElement
               const inNode = t.closest('.react-flow__node, .react-flow__controls, .react-flow__minimap, .react-flow__panel, .canvas-node, .node-composer')
               if (!inNode && t.closest('.react-flow__pane')) {
                 e.stopPropagation()
                 e.preventDefault()
                 openMenu(e.clientX, e.clientY)
                 return
               }
             }
           }}
           onPointerDownCapture={onCanvasPointerDownCapture}
           onPointerDown={onCanvasPointerDown}
           onMouseMove={onCanvasMouseMove} onMouseLeave={resetMagnet}
           onDragOver={onDragOver} onDrop={onDrop}>
        {/* ⚠️ 2026-10-21 用户：「上方画布任务栏的功能做成独立的胶囊按钮，并将任务栏删除」
            → 顶部那条整行任务栏没了，功能拆成**一颗颗独立胶囊**浮在画布上（左上角一排 + 右上角设置），
              风格与底部 dock 那条一致。 */}
        {/* 桌面端：只留顶部拖拽条，**不显示**最小化/最大化/关闭
            （用户 2026-10-25：「画布里面不需要显示」） */}
        <DesktopWindowBar showControls={false} thin />

        {/* 左上角：**一颗胶囊，三个功能段**（用户 2026-10-25：「合并成一个胶囊里面
            但是有三个功能效果」）
              ① [▰ ⌄]        → 项目菜单（回到主页/全部项目/创建新项目/删除项目）
              ② [未命名工作区]  → **工作区名**，单击就地改名（默认「未命名工作区」）
              ③ [画布 1 ⌄]    → **当前工作区里的画布列表**（✓ 当前），展开时浅色实心
            ④ 右侧图标组（分享 / 日志）仍是独立的一颗。*/}
        <div className="pointer-events-none absolute left-3 top-3 z-30 flex items-start gap-1.5">
          <div ref={tlCapRef} className="float-cap tl-cap pointer-events-auto !gap-1 !px-1.5">
            {/* ① 项目菜单 */}
            <button className="tl-trigger" title="项目菜单" onClick={() => { setProjMenu((v) => !v); setCvMenu(false) }}>
              {/* ① 标志：换成新 logo（原来是占位的斜方块 .tl-mark）*/}
              {/* 用户 2026-11-07：「logo 调整大一些，其他去除掉背景色只需要保留无限符号」
                 → tint="none"（不画底板），∞ 会按 tint=none 放大到撑满。
                 随后用户：「在此基础上调整小一点」→ 24 → 21px
                 （注意：撑满后 21px 里的 ∞ 视觉宽度 ≈18px，仍比最初带底板的 21px 大很多）。 */}
              <EliaLogo size={21} className="tl-mark" tint="none" />
              {projMenu ? <ChevronUp size={13} className="opacity-70" /> : <ChevronDown size={13} className="opacity-60" />}
            </button>

            <span className="tl-sep" />

            {/* ② 工作区名：单击改名 */}
            {renaming && renameTarget === 'ws' ? (
              <input
                ref={nameInputRef}
                className="tl-name-input nodrag nowheel"
                value={nameDraft}
                autoFocus
                onChange={(e) => setNameDraft(e.target.value)}
                onBlur={() => void commitRename()}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') { e.preventDefault(); void commitRename() }
                  else if (e.key === 'Escape') { e.preventDefault(); setRenaming(false) }
                  e.stopPropagation()
                }}
              />
            ) : (
              <button className="tl-name" title="单击修改工作区名"
                      onClick={() => { setRenameTarget('ws'); setNameDraft(wsName || '未命名工作区'); setRenaming(true) }}>
                <span className="max-w-[150px] truncate">{wsName || '未命名工作区'}</span>
              </button>
            )}

            <span className="tl-sep" />

            {/* ③ 画布名 + 画布列表 */}
            <div className={`relative flex items-center gap-1 ${cvMenu ? 'tl-open-pill' : ''}`}>
              {renaming && renameTarget === 'cv' ? (
                <input
                  ref={nameInputRef}
                  className="tl-name-input nodrag nowheel"
                  value={nameDraft}
                  autoFocus
                  onChange={(e) => setNameDraft(e.target.value)}
                  onBlur={() => void commitRename()}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') { e.preventDefault(); void commitRename() }
                    else if (e.key === 'Escape') { e.preventDefault(); setRenaming(false) }
                    e.stopPropagation()
                  }}
                />
              ) : (
                <button className="tl-name" title="单击修改画布名"
                        onClick={() => { setRenameTarget('cv'); setNameDraft(name || '画布 1'); setRenaming(true) }}>
                  <span className="max-w-[130px] truncate">{name || '画布 1'}</span>
                </button>
              )}
              <button className="tl-trigger" title="切换画布" onClick={() => { setCvMenu((v) => !v); setProjMenu(false) }}>
                {cvMenu ? <ChevronUp size={13} className="opacity-70" /> : <ChevronDown size={13} className="opacity-60" />}
              </button>
                {/* 画布列表（③ 的下拉）：**只列当前工作区里的画布**，
              这里的「＋」建的是同一工作区下的另一个画布。*/}
              {cvMenu && (
              <div className="tl-menu tl-menu-under pointer-events-auto !min-w-[212px]" onMouseDown={(e) => e.stopPropagation()}>
              <div className="tl-menu-head">
              <span>画布</span>
              <button className="tl-menu-add" title="在同一工作区下新建画布"
                          onClick={async () => {
                            setCvMenu(false)
                            try {
                              await saveNow()
                            } catch (err) {
                              setToast('当前画布没能保存，已取消新建（' + String((err as Error)?.message || err) + '）')
                              return
                            }
                            if (savePausedRef.current) {
                              setToast('当前画布有未保存的改动（版本冲突未解决），已取消新建')
                              return
                            }
                            try {
                              /* auto_name → **服务端算名字**（同工作区最大号+1）。
                                 前端算会重名：新建后本地列表没及时刷新，
                                 连点几次就出现「画布1 画布2 画布3 画布3」（用户 2026-10-25 实测）。 */
                              const c = await api.post('/api/canvases',
                                { ratio: '16:9', workspace: wsName, in_workspace: true, auto_name: true })
                              if (c?.id) {
                                setCvList((old) => [...old, { id: c.id, name: c.name, workspace: wsName, ws_flag: 1 }])
                                window.location.hash = `#/c/${c.id}`
                              }
              } catch { /* ignore */ }
              }}>
                    <Plus size={15} />
                  </button>
                </div>
              <div className="tl-cv-list">
                  {wsCanvases.map((c) => (
                    <div key={c.id} className={`tl-cv-row ${c.id === canvasId ? 'is-on' : ''}`}>
                      <button className="tl-cv-item"
                              onClick={async () => {
                                setCvMenu(false)
                                setCvActionFor('')
                                if (c.id === canvasId) return
                                /* ⚠️⚠️ 保存失败 / **保存被暂停** 都不要切走，
                                   切走 = 直接把这次改动丢掉（用户 2026-11-07 反馈）。
                                   注意 `saveNow()` 在 `savePaused`（版本冲突未解决）时
                                   是 **静默 resolve(null)**、不抛错的 —— 只 try/catch 兜不住。 */
                                try {
                                  await saveNow()
                                } catch (err) {
                                  setToast('当前画布没能保存，已取消切换（' + String((err as Error)?.message || err) + '）')
                                  return
                                }
                                if (savePausedRef.current) {
                                  setToast('当前画布有未保存的改动（版本冲突未解决），已取消切换')
                                  return
                                }
                                window.location.hash = `#/c/${c.id}`
                              }}>
                        <span className="truncate">{c.name}</span>
                      </button>
                      {/* 右侧：当前项显示 ✓；鼠标靠近这一侧时出现「⋯」 */}
                      <span className="tl-cv-right">
                        {c.id === canvasId && <Check size={13} className="tl-cv-check" />}
                        <button className="tl-cv-more" title="更多操作"
                                onClick={(e) => {
                                  e.stopPropagation()
                                  setCvActionFor((v) => (v === c.id ? '' : c.id))
                                }}>
                          <MoreHorizontal size={13} />
                        </button>
                      </span>
                      {/* 操作菜单（参考图：① 在新窗口打开 ② 重命名画布 ③ 复制画布 ④ 删除画布）*/}
                      {cvActionFor === c.id && (
                        <div ref={cvActionRef} className="tl-cv-menu nodrag" onMouseDown={(e) => e.stopPropagation()}>
                          <button onClick={() => {
                            setCvActionFor('')
                            window.open(window.location.href, '_blank')
                          }}>在新窗口打开</button>
                          <button onClick={() => {
                            setCvActionFor('')
                            askConfirm.confirm({
                              title: '重命名画布',
                              message: '给这张画布起个新名字。',
                              cancelText: '取消',
                              okText: '保存',
                              input: { defaultValue: c.name },
                              onOk: async (v) => {
                                const nv = String(v || '').trim()
                                if (!nv || nv === c.name) return
                                try {
                                  await api.patch(`/api/canvases/${c.id}`, { name: nv })
                                  setCvList((old) => old.map((x) => (x.id === c.id ? { ...x, name: nv } : x)))
                                  if (c.id === canvasId) setName(nv)
                                } catch { /* 忽略 */ }
                              },
                            })
                          }}>重命名画布</button>
                          <button onClick={() => {
                            setCvActionFor('')
                            void duplicateCanvas(c)
                          }}>复制画布</button>
                          <button className="is-danger" onClick={() => {
                            setCvActionFor('')
                            askConfirm.confirm({
                              title: '删除画布',
                              message: `「${c.name}」和里面的节点会被删除，且无法恢复。确定删除？`,
                              cancelText: '取消',
                              okText: '确定删除',
                              onOk: async () => {
                                try { await api.del(`/api/canvases/${c.id}`) } catch { /* ignore */ }
                                setCvList((old) => old.filter((x) => x.id !== c.id))
                                if (c.id === canvasId) window.location.hash = ''
                              },
                            })
                          }}>删除画布</button>
                        </div>
                      )}
                    </div>
                  ))}
                  {!wsCanvases.length && <div className="px-3 py-2.5 text-[11px] text-[var(--c-fg-5)]">这个工作区里还没有画布</div>}
                </div>
              </div>
              )}

            </div>
          </div>

          {/* ④ 右侧图标组 */}
          <div className="float-cap tl-cap pointer-events-auto !gap-0.5 !px-1">
            <button className="node-toolbar-btn" title="导出 / 分享当前画布为 JSON"
                    onClick={() => exportJson()}>
              <Share2 size={14} />
            </button>
            <button className="node-toolbar-btn" title="实时运行日志"
                    onClick={() => setLogOpen(!logOpen)}>
              <PanelRight size={14} />
            </button>
          </div>

          {/* 项目菜单（① 的下拉）*/}
          {projMenu && (
            <div className="tl-menu pointer-events-auto" onMouseDown={(e) => e.stopPropagation()}>
              <button onClick={async () => {
                setProjMenu(false)
                try { await saveNow() } catch { /* ignore */ }
                window.location.hash = ''
              }}>回到主页</button>
              <button onClick={async () => {
                setProjMenu(false)
                try { await saveNow() } catch { /* ignore */ }
                try { sessionStorage.setItem('lbv-pending-nav', 'project') } catch { /* ignore */ }
                window.location.hash = ''
              }}>全部项目</button>
              <div className="tl-menu-sep" />
              <button onClick={async () => {
                setProjMenu(false)
                try { await saveNow() } catch { /* ignore */ }
                try {
                  /* 新项目 = **新工作区** + 它的第一张画布「画布 1」 */
                  const n = new Set(cvList.map((c) => c.workspace || '')).size + 1
                  const ws = `未命名工作区 ${n}`
                  const c = await api.post('/api/canvases',
                    { ratio: '16:9', workspace: ws, in_workspace: true, auto_name: true })
                  if (c?.id) {
                    setCvList((old) => [...old, { id: c.id, name: c.name, workspace: ws, ws_flag: 1 }])
                    window.location.hash = `#/c/${c.id}`
                  }
                } catch { /* ignore */ }
              }}>创建新项目</button>
              <button className="is-danger" onClick={() => {
                setProjMenu(false)
                const n = wsCanvases.length
                askConfirm.confirm({
                  title: '删除项目',
                  message: n > 1
                    ? `该工作区下的 ${n} 张画布（连同里面的节点）都会被删除，且无法恢复。确定删除？`
                    : '这张画布和里面的节点都会被删除，且无法恢复。确定删除？',
                  cancelText: '取消',
                  okText: '确定删除',
                  onOk: async () => {
                    /* group=1 → 连同工作区下的画布整组删（用户 2026-10-25） */
                    try { await api.del(`/api/canvases/${canvasId}?group=1`) } catch { /* ignore */ }
                    window.location.hash = ''
                  },
                })
              }}>删除项目</button>
            </div>
          )}

        </div>
        <div className="pointer-events-none absolute right-3 top-3 z-30">
          <button className="float-cap pointer-events-auto" title="设置"
                  onClick={() => setSettingsOpen(true)}>
            <SettingsIcon size={15} />
          </button>
        </div>
        <ReactFlow
          /* ⚠️⚠️ **loose 连接模式**（用户 2026-10-21：「节点两侧皆可牵线，
             不单单只有右侧＋号可以牵线，左侧一样可以」）。
             Strict（默认）只有 **source（右）端口**能起拖；
             loose 允许从 **target（左）端口**起拖，React Flow 会**自动把方向反过来**
             （从左端口拖到别的节点 → 新边是「对方 → 当前节点」）。
             ✅ 方向不用自己算，onConnect 拿到的参数已经是正的。 */
          connectionMode={ConnectionMode.Loose}
          nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={flowEdgeTypes}
          onSelectionChange={({ nodes: selNodes }) => {
            const ids = selNodes.map((n) => n.id)
            selIdsRef.current = ids
            /* 点选节点 → 它的**入边**恢复流光（用户 2026-10-18：
               「再次点击创建的节点又再显示粒子效果」）。
               只在恰好选中 1 个节点时开（多选不播，避免一片乱闪）。 */
            if (ids.length === 1) toggleNodeFlow(ids[0], true)
          }}
          onNodesChange={handleNodesChange} onEdgesChange={handleEdgesChange}
          onConnect={onConnect}
          onSelectionStart={(e: any) => {
            /* 开始框选/选择手势 → 之前"故意多选"的状态作废
               （否则框选结束后工具条状态会错乱） */
            setMultiByIntent(false)
            /* ⚠️ 记录这次手势的**起点是否在节点上**。
               必须用 React Flow 自己的事件对象 —— 我们自己在 wrapper 上监听 mousedown
               会漏收（节点内容区 stopPropagation，实测文本节点就收不到）。
               起点在节点上 = 这是"在节点上按住 Shift 拖"（选择手势），不是框选。 */
            selStartOnNodeRef.current =
              !!(e?.target as HTMLElement | null)?.closest?.('.react-flow__node')
            // 框选进行中：隐藏所有节点 composer（显式加类，不依赖 React Flow 内部类名）
            selectingRef.current = true
            document.querySelector('.react-flow')?.classList.add('selecting')
            // 同时**压制功能栏**：拖动过程中不显示，鼠标松开、选区定下来才出
            //（用户 2026-10-17：「长按左键 / Shift+左键 那个时候不需要显示功能栏」）
            setMarqueeDragging(true)
          }}
          onNodeClick={(e: any) => {
            // 单击节点 = 退出框选分组状态（否则 group-active 会一直压着 composer 不显示）
            if (selGroup) clearSelection()
            /* ⚠️ **Ctrl/Shift + 点击节点 = 用户故意加选** → 允许显示多选工具条。
               这是唯一可靠的"故意多选"信号：
               · 走 React Flow 自己的 onNodeClick（不依赖我们自己的 DOM 监听 ——
                 节点内容区会 stopPropagation，自己在 wrapper 上监听会漏收，实测踩到）；
               · 带修饰键 = 是"点出来的"，不是拖拽顺带的。 */
            if (e?.ctrlKey || e?.metaKey || e?.shiftKey) setMultiByIntent(true)
          }}
          onSelectionEnd={(e: any) => {
            setMarqueeDragging(false)
            // Shift + 左键框选节点：松手后**不再自动弹菜单**，
            // 而是把框中的节点合并显示成「一个大节点」（虚线包围框 + 拖拽柄小点）。
            // 用户按住小点拖到想要的位置松手，才在松手处弹出功能菜单。
            // 用 rf.getNodes() 直读，避免 React state 尚未刷新导致选不中
            selectingRef.current = false
            document.querySelector('.react-flow')?.classList.remove('selecting')
            const selectedIds = rf.getNodes().filter((n) => n.selected).map((n) => n.id)
            if (!selectedIds.length) { setSelGroup(null); return }
            /* ⚠️⚠️ **起点落在节点上 → 不是"框选"，别弹这条工具条**
               （用户 2026-10-20：「没打组出现了一个功能条不知道哪里来的」）。
               React Flow v12 里 **Shift+拖动节点 = 选择手势**（节点不会移动），
               也会走到 onSelectionEnd → 旧代码一律 setSelGroup(选中的) →
               6 动作工具条（保存到资产/创建副本/打组/下载/添加到 Chat/创建为 Skill）凭空弹出。
               ✅ 只有**从空白画布拖出来的框选**才该合并成 selGroup。 */
            if (selStartOnNodeRef.current) { setSelGroup(null); return }
            suppressPaneClickRef.current = { x: e.clientX, y: e.clientY }   // 记录坐标，只吞落在选区内的那次补发 click
            setSelGroup(selectedIds)
          }}
          onConnectStart={(e: any, connectionState: any) => {
            connectingRef.current = true
            connStartedRef.current = true
            /* ⚠️ 这次是从**左端口（target）**起拖的吗？
               loose 模式下 React Flow 会把方向反转，但「拖到空白处新建节点」
               那条路是**我们自己建边**的 → 方向得自己翻（见 onConnectEnd）。
               判据：按下点落在 `.react-flow__handle-left` 上。 */
            connectFromLeftRef.current =
              !!(e.target as HTMLElement | null)?.closest?.('.react-flow__handle-left')
            /* ⚠️ 记下**牵线的那个节点**（用户 2026-10-21：「牵线的那个节点不倾斜」）。
               拖线一开始时鼠标还在源节点上 → 不排除它的话，源节点会先歪一下。 */
            dragFromIdRef.current = connectionState?.fromNode?.id || null
            /* 同上：连线期间的"顺带多选"也要挡（用户 2026-10-20） */
            gestureRef.current = { ids: rf.getNodes().filter((n) => n.selected).map((n) => n.id), kind: 'connect' }
            setGesturing(true)
            setMultiByIntent(false)
            resetMagnet()
            /* 拖动「＋」端口时，让这条线持续流光（用户 2026-10-18：
               「拖动圆形+加号的时候就应该出现流光粒子」）。
               线还没建出来，先造一个 id 占位；松手建节点后新边复用它，粒子无缝接上。 */
            const tmpId = `xy-edge__flow-${Date.now().toString(36)}`
            dragFlowIdRef.current = tmpId
            startFlow(tmpId)
            /* ⚠️ 取节点 id 要**多路兜底**，任何一个拿不到整条线就不会渲染：
               实测 ① `connectionState.fromNode` 在 onConnectStart 阶段可能是 undefined；
                   ② `.connectingfrom` 类在这之前还没加上（实测拖起来后才有）。
               所以最后兜底用 `document.elementFromPoint(按下点)` 反查最近的节点。 */
            const ptEl = document.elementFromPoint(e.clientX, e.clientY)
            const fromId = connectionState?.fromNode?.id
              ?? (document.querySelector('.react-flow__handle.connectingfrom')
                    ?.closest('.react-flow__node')?.getAttribute('data-id'))
              ?? ptEl?.closest('.react-flow__node')?.getAttribute('data-id')
              ?? null
            const rect0 = wrapper.current?.getBoundingClientRect()
            if (fromId) {
              setDragFlow({ fromNodeId: fromId,
                             pointX: e.clientX - (rect0?.left ?? 0),
                             pointY: e.clientY - (rect0?.top ?? 0),
                             side: connectFromLeftRef.current ? 'left' : 'right' })
            }
            /* 拖动过程中实时跟随鼠标（容器坐标，与 ConnectPendingLine 的坐标系一致）。
               ⚠️ 必须用 window 监听：拖拽期间指针会移出节点、React Flow 容器上
               收不到可靠的 move 事件。 */
            const onDragMove = (ev: MouseEvent) => {
              const r = wrapper.current?.getBoundingClientRect()
              if (!r) return
              setDragFlow({ fromNodeId: fromId, pointX: ev.clientX - r.left, pointY: ev.clientY - r.top,
                             side: connectFromLeftRef.current ? 'left' : 'right' })
            }
            /* 在 mouseup 时解绑（once:true 自动移除）。
               ⚠️ 不要用 setTimeout 解绑 —— 那是 0ms 任务，会在第一次 move 之前就跑掉，
               监听等于白挂（拖动时线不会跟着鼠标走）。 */
            const stopDragMove = () => window.removeEventListener('mousemove', onDragMove)
            window.addEventListener('mousemove', onDragMove)
            window.addEventListener('mouseup', stopDragMove, { once: true })
          }}
          onConnectEnd={(e: any, connectionState: any) => {
            connectingRef.current = false
            connStartedRef.current = false
            dragFromIdRef.current = null
            /* ⚠️ 这里**不要**清 connectFromLeftRef：
               「拖到空白处 → 弹「＋」→ 选动作建节点」这条链路上，
               建边发生在**之后的菜单点击**里，那儿还要用这个标记判断方向。
               → 改在 addNodeFromConnect 建完边之后再清。 */
            /* 保留被指向的那个节点（落点）；没落到节点上就保留起点 */
            settleGesture([connectionState?.toNode?.id || connectionState?.fromNode?.id].filter(Boolean) as string[])
            const tmpId = dragFlowIdRef.current
            dragFlowIdRef.current = null
            setDragFlow(null)
            // 从节点拉线松手在空白处：弹出“添加节点”窗口
            if (connectionState?.fromNode && !connectionState?.toNode) {
              const rect = wrapper.current!.getBoundingClientRect()
              const pos = rf.screenToFlowPosition({ x: e.clientX, y: e.clientY })
              /* ⚠️ 这里**不再创建隐形临时节点/临时连线**（2026-10-17 用户要求删除该机制）：
                 它会残留在画布数据里、还会把「一键整理」的排布搅乱。
                 流光由 ConnectPendingLine 那条待定虚线负责表示。 */
              setConnectMenu({
                x: e.clientX - rect.left,
                y: e.clientY - rect.top,
                // 待定虚线用的**容器坐标**下的松手点（用户 2026-10-18 报「线没跟到鼠标」）。
                // ⚠️ 不要用 `rf.screenToFlowPosition` 再转回来：那个函数吃的是**视口坐标**、
                //    返回**容器坐标**，一来一回会和下面的 rect 差一个容器偏移（实测上下偏 54px）。
                //    这里直接存容器坐标，虚线渲染时和锚点用同一套基准。
                pointX: e.clientX - rect.left,
                pointY: e.clientY - rect.top,
                flowX: pos.x,
                flowY: pos.y,
                fromNodeId: connectionState.fromNode.id,
                fromHandleId: connectionState.fromHandle?.id ?? null,
                side: connectFromLeftRef.current ? 'left' : 'right',
                // 拖拽时那条「临时流光」的 id，松手建节点后新边会复用它 → 粒子无缝接上
                pendingEdgeId: tmpId,
                stage: 'plus',
              })
            }
          }}
          onPaneContextMenu={(e) => {
            // 右键直接打开「添加节点」菜单（它第一屏本身就是 LibTV 那套
            // 上传/添加节点/撤销重做/粘贴）。之前另有独立的 ctxMenu，
            // 两者内容几乎一样，看起来就像弹了两层。
            e.preventDefault()
            // 多选（含 Shift 框选）时右键 = 对选中内容操作。
            // 用 selIdsRef（onSelectionChange 持续记录的快照），不要现读 rf.getNodes()。
            const sel = selIdsRef.current
            if (sel.length > 1) { openShiftMenuAt(sel, e.clientX, e.clientY); return }
            openMenu(e.clientX, e.clientY)
          }}
          onNodeContextMenu={(e: any, node: any) => {
            e.preventDefault()
            const rect = wrapper.current!.getBoundingClientRect()
            const fileId = node.data?.fileId as string | undefined
            const hasMedia = !!(fileId && (node.type === 'image' || node.type === 'video' || node.type === 'audio'))
            setNodeCtxMenu({
              x: e.clientX - rect.left,
              y: e.clientY - rect.top,
              // ⚠️ 右键那一刻的画布坐标（粘贴落点）
              flowX: rf.screenToFlowPosition({ x: e.clientX, y: e.clientY }).x,
              flowY: rf.screenToFlowPosition({ x: e.clientX, y: e.clientY }).y,
              nodeId: node.id,
              nodeType: node.type,
              hasMedia,
              mediaFileId: fileId,
              mediaName: (node.data?.title as string) || '',
            })
          }}
          onPaneClick={() => {
            /* 框选组 ⊕ 的按下-松开 → 吞掉补发的这次 click，保住框选 */
            if (groupLinkClickRef.current) { groupLinkClickRef.current = false; return }
            // 框选松手后浏览器会紧跟一次 pane click，这里放过去，否则菜单刚弹出就被关掉
            // 只有当这次点击落在刚框出来的区域内才吞（那是拖选带来的补发 click）
            const box = groupBox
            if (suppressPaneClickRef.current && box) {
              const { x, y } = suppressPaneClickRef.current
              const inside = x >= box.x - 10 && x <= box.x + box.w + 10
                && y >= box.y - 10 && y <= box.y + box.h + 10
              suppressPaneClickRef.current = null
              if (inside) return
            }
            suppressPaneClickRef.current = null
            setMenu(null)
            setShiftMenu(null)
            clearSelection()
            closeConnectMenu()
            /* 点空白画布 → 结束所有流光（用户 2026-10-18：「点击空白画布结束粒子效果」）。
               放在原有的 onPaneClick 里而不是新加一个 prop，否则会把带框选抑制
               逻辑的那个覆盖掉（同名 prop 后者不生效）。
               ⚠️ 必须同时清掉「锁定」：锁定是 FlowEdge 里的自动流动来源，
                  只 stopFlow（清显式来源）的话，锁定的边会继续流 —— 解除不掉。 */
            unlockAllEdges()
            rf.getEdges().forEach((e) => stopFlow(e.id))
            window.dispatchEvent(new CustomEvent('video-node:close'))
            window.dispatchEvent(new CustomEvent('node-panel:close'))
            // 通知节点：点空白画布时退出编辑 —— 但文本节点**有内容时保持编辑**，
            // 空内容才退回引导态（LibTV 行为）。
            window.dispatchEvent(new CustomEvent('canvas:blank-click'))
          }}
          onMoveStart={onMoveStart}
          onMove={onViewMove}
          onMoveEnd={onMoveEnd}
          selectionMode={SelectionMode.Partial}
          /* ⚠️⚠️ **多选键**（用户 2026-10-25 问「Ctrl 点选多选失效？不是 Shift 吗」）。
             React Flow 12 的默认值：`multiSelectionKeyCode = Windows 上 Control / macOS 上 Meta`，
             `selectionKeyCode = Shift`（Shift 是**拖拽框选**，不是点选多选）。
             但默认值在我们这套「节点点一下就展开 composer」的画布上不稳定（实测 Ctrl+点会把
             已选中的清空）→ 这里**显式声明**：Ctrl / Meta / Shift **点选都能加选**，
             同时 Shift 仍然可以拖拽框选（两者不冲突：点 vs 拖由 RF 自己分流）。 */
          multiSelectionKeyCode={['Meta', 'Control', 'Shift']}
          // 画布操作方案（设置 →「画布操作」可切换，默认 classic 即一直以来的习惯）
          // classic：左键拖空白 = 平移；Shift+左键 = 框选
          // libtv  ：左键拖空白 = 框选；空格/中键 = 平移（React Flow 内部
          //          `panOnDrag = panActivationKeyPressed || _panOnDrag`，按空格会强制启用平移）
          // libtv 模式：左键拖空白 = 框选，空/中键 = 平移
          // ⚠️ 空画布（一个节点都没有）时必须让左键回到平移 ——
          //    selectionMode=Partial 且无节点可框时，框选无法开始，画布会「拖不动」。
          /* 空画布（还没有任何节点）时禁用平移：左键/中键都不拖动画布，
             避免误拖后只看到空白。创建首个节点后自动恢复。
             注意：这版 React Flow 没有 panEnabled，只能通过 panOnDrag=false
             关闭左键平移；空格临时平移仍会生效（panActivationKeyPressed）。 */
          /* ⚠️ 经典模式的左键行为**保持原样**（左键拖 = 平移画布）——
             别为了「对齐入口好找」把它改成框选（用户明确反对：「你修改了我当前的经典画布操作」）。
             classic 下的对齐入口走**多选浮动条**：Ctrl/Shift 点选多个节点 → 顶部出现
             「对齐」按钮，与框选路径共用 `alignIconButtons`（见下方多选分支）。 */
          panOnDrag={hasAnyNode ? (isLibtvMode ? [1] : true) : false}
          /* ⚠️⚠️ **滚轮行为按画布模式区分**（用户 2026-10-23：
             「Libtv 操作风格的鼠标滚轮效果是上下滑动，不是缩放」）
             · LibTV 模式 → 滚轮 = **画布上下平移**（panOnScroll + vertical）
               缩放改用双指捏合 / Ctrl+滚轮（d3-zoom 本身保留 ctrl+wheel 缩放）。
             · 经典模式 → 滚轮 = 缩放（保持原样）。
             ⚠️ panOnScrollMode="vertical"：只上下、不左右，跟 LibTV 一致。 */
          zoomOnScroll={hasAnyNode && !isLibtvMode}
          panOnScroll={hasAnyNode && isLibtvMode}
          /* ⚠️ PanOnScrollMode 是 **string enum**，裸字符串 "vertical" 赋值会报 TS 错
             （必须用枚举成员）→ 从 @xyflow/react 转发的枚举导入。 */
          panOnScrollMode={PanOnScrollMode.Vertical}
          zoomOnPinch={hasAnyNode}
          preventScrolling={hasAnyNode}
          selectionOnDrag={isLibtvMode && hasAnyNode}   /* 空画布无框选 */
          /* maxZoom 提到 8：缩放菜单有「缩放至 800%」这一档（用户 2026-10-18 的参考图），
             上限低于 8 的话那档点了也上不去。 */
          minZoom={0.1} maxZoom={8}
          /* ⚠️⚠️ 网格吸附的落点**只由 finalizeDragDrop 一处负责**（用户 2026-10-21
             「网格吸附对齐效果还差一点完整对齐」「每次调整节点都会偏一点」）。
             之前是 **两处**同时吸：
               ① React Flow 的 snapToGrid/snapGrid（拖动中+ 松手都按 GRID_SIZE 取整）；
               ② 我们的 finalizeDragDrop（再按 BEEF_GRID 取整一次）。
             两套取整叠加 → 实测每次微调 5px 的误差是 -5/-9/+3/-3/-7/+5，
             即「位移被吸到 16 的倍数」，肉���就是「每次调都差一点」。
             /* 网格吸附：**只在拖动期间**交给 RF（`snapWhileDragging`），
             松手瞬间自动关闭，避免 RF 再取整一次、把刚对齐到 0px 的边推走。
             最终落位由 finalizeDragDrop 精确处理（命中参考线的轴不吸网格）。
             ⚠️ 曾经的坑：全程 `snapToGrid={false}` → 松手后是吸的，但拖动过程中
                节点跟着鼠标走小数位置（实测 544.37），没有「咔哒吸住」的手感，
                用户报「网格吸附的效果丢失了」。 */
          /* ⚠️⚠️ **网格吸附改为「自己实现」**（用户 2026-10-22：「框选组打组拖动还是会跳回」）。

             原因：React Flow 在**拖动开始那一刻**就把 snapToGrid 读进内部拖拽上下文了，
             之后再改这个 prop 对本次拖动**无效** —— 所以没法「拖组时临时关掉吸附」。

             症状：打组时组坐标 = 成员包围盒 − 内边距，是任意值（如 263.7），不在
             GRID_SIZE=16 的网格点上；snapToGrid 每帧取整 → 拖 6px 就被吸回原点，
             松手看起来就是「弹回之前的位置」。

             ✅ 现在：snapToGrid 全关，吸附在 handleNodesChange 里自己算 ——
                · 拖**组** → 原样放行（自由移动）
                · 拖普通节点 → 按 GRID_SIZE 取整（手感不变） */
          /* ⚠️⚠️ **保持默认的「只渲染视口内元素」**（2026-10-22 两次踩坑的结论）：
             ① 开着（默认）：节点移出视口会被卸载 → 极端情况下（鼠标被移出窗口、
                autoPan 跟不上）拖动会话会断掉，表现为「跳回」；
             ② 关掉：86 节点的画布**全部渲染** → 实测拖动只有 **7.5fps**（每帧 134ms），
                拖动极卡顿，用户感受上更像「跳回」—— 比①更糟。
             所以维持默认，靠 **autoPanOnNodeDrag**（拖到画布边缘时画布自动跟随）
             让节点始终留在视口内，从根上避免卸载。 */
          onlyRenderVisibleElements
          snapToGrid={false}
          snapGrid={[GRID_SIZE, GRID_SIZE]}
          connectionRadius={36}

          onNodeDrag={(e: any, node: any, draggingNodes: any[]) => {
            snapNodeOnDrag(e, node)   // BeefTV 式对齐：指针位移 + 参考线
            // 拖动多选中的任意一个节点 → 其余选中节点同步跟随
            const base = groupBaseRef.current
            if (!base || !draggingNodes?.length) return
            const moving = new Set(draggingNodes.map((n) => n.id))
            const lead = draggingNodes[0]
            const b0 = base[lead.id]
            if (!b0) return
            const dx = lead.position.x - b0.x
            const dy = lead.position.y - b0.y
            if (!dx && !dy) return
            rf.setNodes((nds: any[]) => nds.map((n) => {
              const bb = base[n.id]
              if (!bb || moving.has(n.id)) return n
              /* ⚠️ 跟随节点也要**按轴**处理（用户 2026-10-21）：
                 lead 在拖动中已被 RF 按 snapGrid 取整（snapWhileDragging 开着），
                 而 alignResultRef.offset 是「指针位移 + 对齐修正」的**精确**结果。
                 命中参考线的那条轴必须用精确值，否则一个吸了、一个没吸 → 差一点。
                 自由轴直接用 lead 的位移（它已经吸过网格了）。 */
              const aligned = alignResultRef.current
              const hitX = !!aligned?.guides.vertical
              const hitY = !!aligned?.guides.horizontal
              return {
                ...n,
                position: {
                  x: hitX ? bb.x + aligned!.offset.x : bb.x + dx,
                  y: hitY ? bb.y + aligned!.offset.y : bb.y + dy,
                },
              }
            }))
          }}
          onNodeDragStart={(e: any, _n: any) => {
            /* ⚠️ 拖动开始 → 打开 RF 的实时网格吸附（用户报「网格吸附丢失」）。
               必须早于 RF 的第一帧位移，否则第一帧还是小数值、看着像没吸。 */
            setDragging(true)
            setSnapLines([]); snapActiveRef.current = false; snapTargetRef.current = null
            setViewMoving(true); document.querySelector('.react-flow')?.classList.add('canvas-interacting')
            /* ⚠️ BeefTV 同款流程：拖动开始时记下**指针起点**与各节点的初始位置，
               之后用「指针位移」算对齐（不看 RF 已取整过的节点位置）。 */
            dragStartPtrRef.current = { x: e.clientX, y: e.clientY }
            /* ⚠️ 被拖的节点本身一定要算进去：RF 可能在 dragStart 之前还没把它标成 selected
               （第一次点住就拖的常见情况）→ 选区里少了它 → 对齐上下文为空 → 参考线不出现。 */
            const ids = new Set<string>(rf.getNodes().filter((n: any) => n.selected).map((n: any) => n.id))
            if (_n?.id) ids.add(_n.id)
            beginAlign([...ids])
            /* 用 **mousedown 那一刻**的选区（见 selAtMouseDownRef 的说明） */
            gestureRef.current = { ids: rf.getNodes().filter((n) => n.selected).map((n) => n.id), kind: 'drag' }
            setGesturing(true) }}
          onNodeDragStop={(_e: any, _n: any, dragged: any[]) => {
            setSnapLines([])
            setViewMoving(false)
            /* ⚠️⚠️ **松手瞬间先关掉拖动态**（用户报「网格吸附丢失」的另一半）：
               `snapWhileDragging` 依赖它，关掉后 RF 不再对最后一帧取整，
               不会把 finalizeDragDrop 刚算好的精确落位（尤其命中参考线的那条轴）
               又推走最多 ±8px。
               ⚠️ 顺序很关键：必须先 setDragging(false) 再算落位，
                  否则 RF 那一帧的取整会和落位计算打架（老 bug：每次调都差一点）。*/
            setDragging(false)
            /* 落位：BeefTV 同款 —— 指针位移 + 对齐修正（可选再吸到 16px 网格） */
            finalizeDragDrop((dragged || []).map((d: any) => d.id).length
              ? (dragged || []).map((d: any) => d.id) : (_n ? [_n.id] : []))
            /* 保留被拖动的那个节点（其余"顺带"选中的取消） */
            settleGesture(((dragged || []).map((d: any) => d.id).length
              ? (dragged || []).map((d: any) => d.id)
              : (_n ? [_n.id] : [])))
            /* 拖动节点也要解掉 canvas-interacting（拖画布那条由 MutationObserver 自动管）。
               并重算靠近态：节点位置变了 → 连线在屏幕上的位置也变了，
               而鼠标通常没动，不重算的话粒子会停在错的状态上。 */
            document.querySelector('.react-flow')?.classList.remove('canvas-interacting')
            revalidateEdges()
            groupBaseRef.current = null
            /* 拖动节点 → 路径变了 → 重播一次流光（用户 2026-10-18）。
               只重播**与被拖节点相连**的边；等 80ms 让 React Flow 先把新坐标提交。 */
            if (dragged?.length) {
              const ids = new Set(dragged.map((d: any) => d.id))
              window.setTimeout(() => {
                rf.getEdges()
                  .filter((x) => ids.has(x.source) || ids.has(x.target))
                  .forEach((x) => playFlow(x.id))
              }, 80)
            }
            snapActiveRef.current = false
          }}
          proOptions={{ hideAttribution: true }}
          colorMode={theme === 'light' ? 'light' : 'dark'}   // libtv / oii 属深色系
        >
          <Background variant={BackgroundVariant.Dots} gap={GRID_SIZE} size={1.1} color={graphColors.dots} />
          {/* 小地图：常驻 DOM 靠 transform 从下往上滑出（条件渲染无法做动画）。
              位置锚定在左下角「显示/隐藏小地图」按钮的**正上方**。

              ⚠️⚠️ 位置必须**按按钮实测坐标算**（minimapPos），不能写死
              `!bottom-14 !left-3`：左下角那排工具栏有 6 个按钮，小地图按钮在第 4 位，
              写死 left:12px 实测水平偏 76px；工具栏按钮一增减偏移还会变。
              ⚠️⚠️ 纠正量要用 **`left`/`bottom` 内联值**，**不要**叠在 `transform` 里：
              MiniMap 自带 `translateY(130%) scale(0.94)` 的滑出动画（class 里的
              transition + 我传的 transform），把位移叠进去会和它打架 ——
              实测叠出来是 `translate(0,147px)`，dx 被吃掉、dy 反向把小地图推出屏幕。
              ✅ 改成直接改 `left`/`bottom`（基准位置），transform 只留给滑出动画。 */}
          <MiniMap pannable zoomable position="bottom-right"
                   className="!z-10 transition-all duration-300 ease-out"
                   style={{
                     width: 168, height: 116,
                     // ⚠️ 必须 `position:fixed` + **margin 归零**：
                     //   React Flow 的 `.react-flow__minimap` 自带 `margin:15px`
                     //   （实测 styleLeft:103 → 实际渲染 x:118，正好差这个 margin）。
                     //   ⚠️ fixed 定位下 margin **依然参与** left/top 的计算 ——
                     //      我一度以为 fixed 会忽略 margin，实测并不会。
                     //   ✅ 直接内联 margin:0 把它消掉，坐标就是所见即所得。
                     position: 'fixed',
                     margin: 0,
                     // 量到按钮前先藏在左下角，量到后移到按钮正上方
                     left: minimapPos?.left ?? 12,
                     top: minimapPos?.top ?? (window.innerHeight - 172),
                     transform: minimapOpen ? 'translateY(0) scale(1)' : 'translateY(130%) scale(0.94)',
                     opacity: minimapOpen ? 1 : 0,
                     pointerEvents: minimapOpen ? 'auto' : 'none',
                   }}
                   bgColor={graphColors.mapBg} maskColor={graphColors.mapMask}
                   nodeColor={graphColors.node} nodeStrokeColor={graphColors.nodeStroke} />
        </ReactFlow>

        {/* 空画布引导：提示 + 功能列表作为一组，整体在画布中垂直居中 */}
        {nodes.length === 0 && (
          <div className="pointer-events-none absolute inset-0 z-10 flex flex-col items-center justify-center gap-7">
            {/* 提示一行 */}
            <div className="flex items-center gap-1.5 text-[#a8a8a8]">
              <MousePointer2 size={15} />
              <span className="text-[13.5px] text-[#c8c8c8]">双击画布</span>
              <span className="text-[13.5px] text-[#7a7a7a]">自由生成节点</span>
            </div>

            {/* 功能列表（胶囊按钮排） */}
            {/* ⚠️ 尺寸以**用户 2026-10-20 指定为准**：每颗 **200 × 55.99**、间距 5、
                底色 **#222222**、描边 #2e2e2e、圆角 14、字号 14、图标 17。
                （此前按真实站截图量的是 140.7 × 39，实际用户要求更大） */}
            <div className="pointer-events-auto flex flex-wrap items-center justify-center gap-[5px] px-6">
              {([
                ['image', ImageIcon, '图片生成'],
                ['video', Film, '视频生成'],
                ['audio', Music, '音频生成'],
                ['script', ScrollText, '剧本生成'],
                ['__edit', Scissors, '智能剪辑', true],
              ] as [string, typeof FileText, string, boolean?][]).map(([t, Icon, label, disabled]) => (
                <button key={t} disabled={disabled}
                        onClick={() => { if (!disabled) addNodeSimple(t) }}
                        /* 尺寸按用户 2026-10-20 指定：**200 × 55.99** */
                        style={{ width: 200, height: 55.99 }}
                        /* ⚠️ 文字色**不能用 var(--c-fg)**：画布底色是固定的深色，
                           但变量跟着全局主题走 —— 浅色主题下 --c-fg 是 #1b1b1b，
                           深字压深底 → 完全看不见（实测就踩了这个坑）。
                           画布永远深色，所以这里写死浅色文字。 */
                        className={`flex items-center justify-center gap-2.5 rounded-[14px] border
                          border-[#2e2e2e] bg-[#222222] text-[14px] transition ${
                          disabled
                            ? 'cursor-not-allowed text-[#8a8a8a] opacity-60'
                            : 'text-[#ededed] hover:border-[#3a3a3a] hover:bg-[#2a2a2a] hover:text-white'
                        }`}>
                  <Icon size={17} />
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* 「当前视野没有节点」提示条：贴在 dock 上方 2px（dock 条底 20px + 高 56px = 顶 76px）。
            「返回节点」= 把视野拉回有节点的地方（fitView 适应屏幕）。 */}
        {emptyView && !emptyViewClosed && (
          <div className="pointer-events-none absolute bottom-[70px] left-1/2 z-40 -translate-x-1/2">
            <div className="pointer-events-auto flex items-center gap-3 rounded-2xl
                            border border-[var(--c-border)] bg-[var(--c-surface)]/95
                            px-4 py-2.5 shadow-[var(--sh-panel)] backdrop-blur">
              <span className="text-[13.5px] text-[var(--c-fg-2)]">当前视野没有节点</span>
              <button onClick={() => rf.fitView({ padding: 0.2, maxZoom: 1 })}
                      className="rounded-lg bg-[var(--c-surface-2)] px-3 py-1.5 text-[13px]
                                 text-[var(--c-fg)] transition hover:bg-[var(--c-hover)]">
                返回节点
              </button>
              <button onClick={() => setEmptyViewClosed(true)}
                      className="rounded-lg p-1 text-[var(--c-fg-3)] transition hover:bg-[var(--c-hover)]"
                      title="关闭提示">
                <X size={15} />
              </button>
            </div>
          </div>
        )}

        {/* 底部浮动 Dock（对齐 LibTV：添加 / 选择 / 框选 / 撤销重做 / 适应屏幕 + 蓝色主按钮） */}
        {/* ⚠️ 2026-10-21 用户：「整个 dock 栏向下调整一点」——
            bottom-5(20px) → bottom-3(12px)，整条往下挪 8px。 */}
        {/* ⚠️ dock 位置四选一（用户 2026-10-22）。定位交给 CSS 的
            `.dock-pos-*` 类，图标在左/右时自动改成竖排。 */}
        <div className={`pointer-events-none absolute z-30 dock-pos-${dockPos}`}>
          {/* relative 只作为「挂在 Dock 外侧」的气泡按钮的定位参照 */}
          <div className="relative">
          {/* ⚠️ 2026-10-21 用户：「完美复刻 LibTV 的 dock 栏」——
              LibTV 那条 bar：白底大「+」→ 指针(操作方式) → 素材库 → 角色库 → 生成历史
              → 细分隔线 → 快捷键(键盘) → 使用说明(问号)。
              撤销/重做/适应屏幕三颗按钮被 LibTV 去掉了（用快捷键），我们照做：
              快捷键面板里仍能改键位，Ctrl+Z / Ctrl+Shift+Z / Ctrl+0 依旧可用。 */}
          <div className="dock-bar pointer-events-auto">
            {/* ① 白底大「+」：添加节点 */}
            <button ref={dockAddRef} data-add-trigger className="dock-add" title="添加节点"
                    onClick={() => {
                      /* 面板贴着「+」的左边缘往上弹（LibTV 的位置） */
                      const b = dockAddRef.current?.getBoundingClientRect()
                      if (b) {
                        /* ⚠️ 2026-10-21 用户：「dock 栏菜单展出来应该是居中对齐的方式，
                           现在是左对齐」→ 面板**中心线对准「+」按钮**，
                           而不是左边缘贴着「+」的左边缘。 */
                        /* ⚠️ 面板方向跟着 dock 位置走（用户 2026-10-22）：
                           底部 dock → 面板在上方；顶部 → 下方；左侧 → 右侧；右侧 → 左侧。 */
                        const M = 12
                        if (dockPos === 'left') {
                          setAddPanelPos({
                            left: Math.min(b.right + 10, window.innerWidth - ADD_PANEL_W - M),
                            top: Math.round(b.top + b.height / 2 - 200),
                            bottom: 0, side: 'right',
                          })
                        } else if (dockPos === 'right') {
                          setAddPanelPos({
                            left: M,
                            right: Math.round(window.innerWidth - (b.left - 10)),
                            top: Math.round(b.top + b.height / 2 - 200),
                            bottom: 0, side: 'left',
                          })
                        } else if (dockPos === 'top') {
                          setAddPanelPos({
                            left: Math.max(M, Math.min(
                              Math.round(b.left + b.width / 2 - ADD_PANEL_W / 2),
                              window.innerWidth - ADD_PANEL_W - M)),
                            top: Math.round(b.bottom + 10),
                            bottom: 0, side: 'bottom',
                          })
                        } else {
                          setAddPanelPos({
                            left: Math.max(M, Math.min(
                              Math.round(b.left + b.width / 2 - ADD_PANEL_W / 2),
                              window.innerWidth - ADD_PANEL_W - M)),
                            bottom: Math.round(window.innerHeight - b.top + 10),
                            side: 'top',
                          })
                        }
                      }
                      setAddPanelOpen((v) => !v)
                    }}>
              <Plus size={22} strokeWidth={2.4} />
            </button>
            {/* ② 操作方式：默认我们自己的操作（经典：左键拖动＝平移画布） */}
            <button ref={dockModeRef} className={`dock-ico ${modeMenuOpen ? 'dock-btn-active' : ''}`}
                    title="操作方式：移动 / 抓手工具"
                    onClick={() => { setModeMenuOpen((v) => !v); setLibMenuOpen(false); setHelpMenuOpen(false);
                                     setShortcutsOpen(false) }}>
              <MousePointer2 size={19} />
            </button>
            {/* ③ 素材库（不变） */}
            <button ref={dockLibRef} className={`dock-ico ${libMenuOpen ? 'dock-btn-active' : ''}`}
                    title="素材库：风格库 / 特效库 / 工具箱"
                    onClick={() => { setLibMenuOpen((v) => !v); setModeMenuOpen(false); setHelpMenuOpen(false);
                                     setShortcutsOpen(false) }}>
              <Shapes size={19} />
            </button>
            {/* ④ 角色库 */}
            <button className="dock-ico" title="角色库"
                    onClick={() => { setRoleOpen(true); setModeMenuOpen(false); setHelpMenuOpen(false);
                                     setShortcutsOpen(false) }}>
              <Smile size={19} />
            </button>
            {/* ⑤ 生成历史 */}
            <button className="dock-ico" title="生成历史"
                    onClick={() => { setHistoryOpen(true); setModeMenuOpen(false); setHelpMenuOpen(false);
                                     setShortcutsOpen(false) }}>
              <HistoryIcon size={19} />
            </button>
            <span className="dock-sep" />
            {/* ⑥ 快捷键（可自定义）
               ⚠️ 用户 2026-10-21 定稿：「dock栏快捷键布局应该是展开的菜单…应该直接展开，
                  而不是多出来一个按钮」——
                  · 旧行为①：点图标**直接弹居中大面板** → 和 dock 里其他入口不一致；
                  · 旧行为②（我做的一版）：先弹一层只有「快捷键」一项的菜单 → **多绕一步**，也不对；
                  ✅ 最终：点图标**直接把快捷键列表贴着 dock 向上展开**（无中间层），
                  列表内每一行可点击/可改键，与素材库、操作方式那几个下拉同一套观感。 */}
            <button ref={dockShortcutsRef}
                    className={`dock-ico ${shortcutsOpen ? 'dock-btn-active' : ''}`}
                    title="快捷键（可自定义）"
                    onClick={() => { setShortcutsOpen((v) => !v); setModeMenuOpen(false);
                                     setHelpMenuOpen(false); setLibMenuOpen(false) }}>
              <Keyboard size={19} />
            </button>
            {/* ⑦ 使用说明 */}
            <button ref={dockHelpRef} className={`dock-ico ${helpMenuOpen ? 'dock-btn-active' : ''}`}
                    title="使用说明"
                    onClick={() => { setHelpMenuOpen((v) => !v); setModeMenuOpen(false); setLibMenuOpen(false) }}>
              <HelpCircle size={19} />
            </button>
          </div>

          {/* ② 操作方式下拉（LibTV 参考图：移动 V / 抓手工具 H，默认我们的操作） */}
          {modeMenuOpen && createPortal(
            <>
              <div className="fixed inset-0 z-[54]" onClick={() => setModeMenuOpen(false)} />
              <PanelBox pos={modePos}
                       className="w-[200px] rounded-xl border border-[var(--c-border)]
                                  bg-[var(--c-surface)] p-1.5 shadow-[var(--sh-panel)]">
                <button className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left
                                    transition hover:bg-[var(--c-hover)] ${!isLibtvMode ? 'bg-[var(--c-hover)]' : ''}`}
                        onClick={() => { setCanvasMode('classic'); setModeMenuOpen(false) }}>
                  <MousePointer2 size={16} className="shrink-0 text-[var(--c-fg-2)]" />
                  <span className="text-[13px] text-[var(--c-fg)]">移动</span>
                  <span className="ml-auto text-[11.5px] text-[var(--c-fg-5)]">V</span>
                </button>
                <button className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left
                                    transition hover:bg-[var(--c-hover)] ${isLibtvMode ? 'bg-[var(--c-hover)]' : ''}`}
                        onClick={() => { setCanvasMode('libtv'); setModeMenuOpen(false) }}>
                  <Hand size={16} className="shrink-0 text-[var(--c-fg-2)]" />
                  <span className="text-[13px] text-[var(--c-fg)]">抓手工具</span>
                  <span className="ml-auto text-[11.5px] text-[var(--c-fg-5)]">H</span>
                </button>
              </PanelBox>
            </>,
            document.body,
          )}

          {/* ⑥ 快捷键：点键盘图标**直接**把列表贴着 dock 向上展开（无中间菜单层）。
               用户 2026-10-21 定稿：「应该直接展开，而不是多出来一个按钮」。
               结构与素材库 / 操作方式那几个下拉完全同一套：遮罩 + 锚定面板 + 底部尖角。 */}
          {shortcutsOpen && createPortal(
            <>
              <div className="fixed inset-0 z-[54]" onClick={() => setShortcutsOpen(false)} />
              {/* 面板外观由 ShortcutsDockPanel 自己负责，这里只负责「摆位 + 尖角」 */}
              <PanelBox pos={shortcutsPos}>
                <ShortcutsDockPanel onClose={() => setShortcutsOpen(false)} />
              </PanelBox>
            </>,
            document.body,
          )}

          {/* ⑦ 使用说明下拉（只保留「使用说明」这一项） */}
          {helpMenuOpen && createPortal(
            <>
              <div className="fixed inset-0 z-[54]" onClick={() => setHelpMenuOpen(false)} />
              <PanelBox pos={helpPos}
                       className="w-[168px] rounded-xl border border-[var(--c-border)]
                                  bg-[var(--c-surface)] p-1.5 shadow-[var(--sh-panel)]">
                <button className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left
                                   transition hover:bg-[var(--c-hover)]"
                        onClick={() => { setHelpMenuOpen(false); setGuideOpen(true) }}>
                  <BookOpen size={16} className="shrink-0 text-[var(--c-fg-2)]" />
                  <span className="text-[13px] text-[var(--c-fg)]">使用说明</span>
                </button>
              </PanelBox>
            </>,
            document.body,
          )}

          {/* 「素材库」向上展开的菜单（用户 2026-10-17 给的参考图）。
            从 dock 里的按钮正上方弹出，底部带小尖角指向按钮；点空白处关闭。 */}
        {libMenuOpen && createPortal(
          <>
            <div className="fixed inset-0 z-[54]" onClick={() => { setLibMenuOpen(false); setLibMenuView('root') }} />
            {/* 位置：Dock 胶囊变高后（40px 按钮 + 上下 8px 内边距 = 56）这里跟着抬到 74，
                保持和胶囊之间约 18px 的间距 */}
            <PanelBox pos={libPos}
                       className="w-[268px] rounded-xl border border-[var(--c-border)]
                                  bg-[var(--c-surface)] p-1.5 shadow-[var(--sh-panel)]">
              {/* 尖角 */}
              <span className="absolute -bottom-[6px] left-1/2 h-3 w-3 -translate-x-1/2 rotate-45
                               border-b border-r border-[var(--c-border)] bg-[var(--c-surface)]" />

              {libMenuView === 'root' ? (
                <>
                  <div className="px-2.5 py-2 text-[12px] font-medium text-[var(--c-fg-4)]">素材库</div>
                  <button className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2.5 text-left transition hover:bg-[var(--c-hover)]"
                          onClick={() => { setStyleLibOpen(true); setLibMenuOpen(false) }}>
                    <Shapes size={17} className="shrink-0 text-[var(--c-fg-2)]" />
                    <span className="text-[13px] text-[var(--c-fg)]">风格库</span>
                    <span className="ml-auto rounded-md bg-[var(--c-surface-2)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--c-fg-3)]">NEW</span>
                  </button>
                  <button className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2.5 text-left transition hover:bg-[var(--c-hover)]"
                          onClick={() => setLibMenuView('effects')}>
                    <Sparkles size={17} className="shrink-0 text-[var(--c-fg-2)]" />
                    <span className="text-[13px] text-[var(--c-fg)]">特效库</span>
                    <span className="ml-auto rounded-md bg-[var(--c-surface-2)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--c-fg-3)]">NEW</span>
                  </button>
                  <button className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2.5 text-left transition hover:bg-[var(--c-hover)]"
                          onClick={() => { setLibraryOpen(true); setLibMenuOpen(false) }}>
                    <Box size={17} className="shrink-0 text-[var(--c-fg-2)]" />
                    <span className="text-[13px] text-[var(--c-fg)]">打开工具箱</span>
                  </button>
                </>
              ) : (
                <>
                  <button className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition hover:bg-[var(--c-hover)]"
                          onClick={() => setLibMenuView('root')}>
                    <ChevronRight size={14} className="rotate-180 text-[var(--c-fg-4)]" />
                    <span className="text-[12px] text-[var(--c-fg-3)]">特效库</span>
                  </button>
                  <div className="max-h-[320px] overflow-y-auto px-0.5 pb-0.5">
                    {EFFECT_PRESETS.map((e) => (
                      <button key={e.name}
                              className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition hover:bg-[var(--c-hover)]"
                              title="插入到画布中心，作为提示词起点"
                              onClick={() => insertEffect(e.prompt)}>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[12.5px] text-[var(--c-fg)]">{e.name}</span>
                          <span className="block truncate text-[10.5px] text-[var(--c-fg-5)]">{e.hint}</span>
                        </span>
                        <Plus size={13} className="shrink-0 text-[var(--c-fg-5)]" />
                      </button>
                    ))}
                  </div>
                </>
              )}
            </PanelBox>
          </>,
          document.body,
        )}

        {/* 打开 AI 对话栏的气泡按钮：**独立在 Dock 胶囊之外** —— 不并进那个圆角容器，
              而是贴在胶囊右侧、留 12px 缝，视觉上和 Dock 是并列的一个圆按钮。
              位置用 absolute + left-full 挂出去，这样 Dock 胶囊本身仍然**精确居中**，
              不会因为多出一个按钮被整体推歪。
              面板收起时它「落回」这里，展开时「起飞」消失（缩到 0 + 淡出）。
              它的中心点被面板拿去当 transform-origin，所以外面套一层不做变换的 slot，
              保证随时量到的位置都准（按钮自己在缩放，量它会抖）。
              按钮保持常挂 DOM：不挂就没法做「飞出去 / 落回来」的过渡。 */}
          <span
            data-ai-dock-slot
            /* ⚠️ bottom-[6px]：让这颗圆与 dock 里的图标**同一水平线**
               （dock 上下内边距各 6px，图标正好在 6~48 之间），
               之前贴底（bottom-0）显得比图标低一截。 */
            /* ⚠️ 定位全部交给 CSS（`.dock-pos-* [data-ai-dock-slot]`）——
               这里只留基础样式，别再写 Tailwind 定位类，否则会盖掉 CSS。 */
            className="pointer-events-auto absolute flex items-center justify-center"
            style={{ width: 42, height: 42 }}>
            <button
              data-ai-dock-btn
              aria-hidden={sidebarOpen}
              /* ⚠️ 2026-10-21 用户：「塑料感太重了」——
                 原来是高饱和实心蓝 + 硬投影，像一块塑料贴片；
                 现在改成与 dock 一致的中性面 + 淡描边 + 柔阴影（.dock-ai）。 */
              className="dock-ai shrink-0"
              style={{
                width: 42, height: 42,
                transform: sidebarOpen ? 'scale(0)' : 'scale(1)',
                opacity: sidebarOpen ? 0 : 1,
                pointerEvents: sidebarOpen ? 'none' : 'auto',
                // 打开：按钮立刻飞走；收起：等面板缩回快落地了再弹回来（延迟见 dockAnim）
                transition: sidebarOpen ? ICON_OPEN_TRANSITION : ICON_CLOSE_TRANSITION,
              }}
              title={sidebarOpen ? 'AI 对话栏已打开' : '打开 AI 对话栏'}
              onClick={() => setSidebarOpen(true)}>
              <MessageCircle size={18} />
            </button>
          </span>
          </div>
        </div>

        {/* 整理画布后的确认条：停在「整理画布」按钮正上方（用户要求）。
            觉得排得不好就点「还原」，把每个节点放回整理前的位置。 */}
        {layoutUndo && (
          <div className="absolute bottom-14 left-3 z-40 w-[248px] rounded-xl
                          border border-[var(--c-border)] bg-[var(--c-surface)]/95 p-3
                          shadow-[var(--sh-panel)] backdrop-blur">
            <div className="text-[12.5px] font-medium text-[var(--c-fg)]">
              是否保留此次整理结果？
            </div>
            <div className="mt-2.5 flex items-center justify-end gap-2">
              <button className="rounded-lg px-3 py-1.5 text-[12px] text-[var(--c-fg-2)] transition
                                 hover:bg-[var(--c-hover,var(--c-border))]"
                      onClick={() => undoLayout()}>还原</button>
              <button className="rounded-lg bg-[var(--c-surface-2)] px-3 py-1.5 text-[12px]
                                 font-medium text-[var(--c-fg)] transition hover:brightness-110"
                      onClick={() => setLayoutUndo(null)}>保留</button>
            </div>
          </div>
        )}

        {/* 左下状态栏：资产管理 / 连线显隐 / 一键整理 / 小地图 / 缩放。
            返回、画布名、日志、导出已挪到**左上角任务栏**，设置挪到右上角（用户 2026-10-18）。 */}
        {/* ⚠️ 2026-10-21 用户：「这五个都放在一个胶囊不要分开，
             默认是不显示背景颜色，再次点击显示灰白色」。
           → 整排（资产管理 / 连线 / 整理 / 小地图 / 网格吸附 / 缩放）合并进**一个**胶囊容器；
             容器内的项**默认透明无底色**；开关切到「开」时给**灰白色**底
             （不再是高饱和蓝 —— 那看着像"被选中"，不像"开关打开"）。 */}
        {/* ⚠️ 底色跟**画布背景**对齐（用户 2026-10-25：「左下角任务栏改成深色，
            跟画布背景颜色对齐」）。原来用的 `--c-surface`（比画布亮一档），
            在深色主题下像贴了一块灰板；改成 `--c-app` 后只剩描边和模糊，
            和画布融为一体。 */}
        {/* ⚠️ **完全融入画布**（用户 2026-10-25：「左下角明显有一圈实线，将实线删除，
             跟背景颜色融为一体」）：
             · 去 border —— 实线就是它
             · 去 bg + 去 backdrop-blur —— 半透明底 + 背景模糊会在画布网格上
               留下一个淡的圆角矩形（比描边更隐蔽），底色透明才真正「融为一体」。 */}
        <div className="absolute bottom-3 left-3 z-40 flex items-center gap-0.5 rounded-xl
                        border-none bg-transparent px-1.5 py-1">
          <button className="flex items-center gap-1.5 rounded-lg px-2 py-1 text-[11.5px] text-[var(--c-fg-3)] transition hover:text-[var(--c-fg)]"
                  title="资产管理（素材库）" onClick={() => { const n = !libraryOpen; setLibraryOpen(n); if (n) { setStyleLibOpen(false) } }}>
            <FolderOpen size={13} /> 资产管理
          </button>
          {/* 节点连线显示开关：默认开启，点一下隐藏，再点恢复。
              ⚠️ 关闭时给个**橙色警示底 + 常显文字**，别只靠图标变化 ——
                 用户已经因为"以为连线丢了"报过一次（2026-10-18）。 */}
          <button className={`status-chip !h-7 !w-7 ${edgesVisible ? 'status-chip-on' : '!bg-amber-500/20 !text-amber-400'}`}
                  title={edgesVisible ? '隐藏节点连线' : '节点连线已隐藏 · 点击恢复显示'}
                  onClick={(e) => { e.stopPropagation(); setEdgesVisible((v) => !v) }}>
            {edgesVisible ? <Link2 size={13} /> : <Link2Off size={13} />}
            {!edgesVisible && <span className="absolute -top-4 left-1/2 -translate-x-1/2 whitespace-nowrap text-[9px] text-amber-400">连线已隐藏</span>}
          </button>
          {/* ⚠️ 这里必须调 `doAutoLayout`（人物/场景/道具各一行、每行 6 个换行、
              视频离远点），**不是**旧的 `autoLayoutCanvas()`。 */}
          <button className="status-chip !h-7 !w-7"
                  title="一键整理：人物/场景/道具图片各一行，每行 6 个换行，视频节点离远点"
                  onClick={() => doAutoLayout()}>
            <LayoutGrid size={13} />
          </button>
          <button ref={minimapBtnRef} className={`status-chip !h-7 !w-7 ${minimapOpen ? 'status-chip-on' : ''}`}
                  title="显示 / 隐藏小地图"
                  onPointerDown={(e) => { e.stopPropagation(); setMinimapOpen((v) => !v) }}
                  onClick={(e) => e.preventDefault()}>
            <MapIcon size={13} />
          </button>
          {/* 网格吸附开关：开着拖节点会对齐网格，关着可以自由摆放。
              ⚠️ 用「高亮/不高亮」表达状态，并保留 title 说明当前行为 ——
                 这类开关光看图标分不出「开着」还是「关着」。 */}
          <button className={`status-chip !h-7 !w-7 ${snapToGrid ? 'status-chip-on' : ''}`}
                  title={snapToGrid ? '网格吸附：已开启（点击关闭）' : '网格吸附：已关闭（点击开启）'}
                  onClick={(e) => { e.stopPropagation(); setSnapToGrid((v) => !v) }}>
            <Grid3x3 size={13} />
          </button>
          {/* 缩放：之前是只读徽标（点了没反应），现在点它展开缩放菜单
              （LibTV 参考图：百分比输入 / 放大 / 缩小 / 适合屏幕 / 三档预设）。 */}
          <span ref={zoomBadgeRef}
                className={`rounded-lg px-2 py-1 text-[11.5px] tabular-nums transition ${
                  zoomMenuOpen
                    ? 'bg-[var(--c-chip-on)] text-[var(--c-fg)]'
                    : 'text-[var(--c-fg-4)] hover:text-[var(--c-fg)] cursor-pointer'}`}
                title="缩放（点击展开菜单）"
                /* ⚠️ 用**显式赋值**而不是 `setZoomMenuOpen(v => !v)`：
                   菜单内部有个「点外面关闭」的 mousedown 监听，它**先于** click 触发
                   并调 onClose()。若这里再 toggle，读到的是**已被 mousedown 改成
                   false 的旧值** → 取反又变 true → 面板弹回来、关不掉
                   （与 Skill / 模型 / 附件面板同一个坑，四处都要这么写）。 */
                onClick={(e) => { e.stopPropagation(); setZoomMenuOpen(!zoomMenuOpen) }}>
            <ZoomBadge />
          </span>
          {zoomMenuOpen && (
            <ZoomMenuPanel
              zoom={rf.getZoom()}
              anchorRef={zoomBadgeRef}
              onClose={() => setZoomMenuOpen(false)}
              onFit={() => rf.fitView({ padding: 0.2, maxZoom: 1 })}
              onZoom={(z) => rf.zoomTo(z, { duration: 200 })}
            />
          )}
        </div>

        {/* 画布内左上的浮动画布名徽章已移除 —— 顶栏胶囊里已经显示了画布名，
            两处同时显示会出现重复。（若要恢复，放回下面这段即可）
        <div className="pointer-events-none absolute left-4 top-3 z-10">
          <div className="pointer-events-auto rounded-lg border border-[var(--c-border)] bg-[var(--c-surface)]/90 px-3.5 py-1.5 text-sm text-[var(--c-fg-2)] backdrop-blur">
            {name || '画布'}
          </div>
        </div>
        */}

        {/* 右键/双击菜单（分级） */}
        {menu && (
          <>
            <div className="fixed inset-0 z-[56]" onClick={() => setMenu(null)}
                 onContextMenu={(e) => { e.preventDefault(); setMenu(null) }} />
            {/* 容器不能加 overflow-*，「素材库」的子菜单要向右飞出菜单 */}
            {/* ⚠️ 用户 2026-10-18：宽度由 w-64(256px) 依次调到 330 → 240 → 210px。
               下面的 MENU_W 必须同步 —— 定位时用它算「菜单贴右边界」的位置，
               不然菜单右半截会被推出屏幕。 */}
            <div className="absolute z-[57] w-[210px] rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] py-1.5 shadow-2xl"
                 style={{
                   // 右侧预留 200px 给「素材库」飞出的子菜单，否则菜单贴右边界时
                   // 子菜单会飞出屏幕、看起来像被挤在菜单里面
                   left: Math.max(8, Math.min(menu.x, (wrapper.current?.clientWidth || 9999) - MENU_W - 200)),
                   top: menu.y,
                 }}>

              {menuView === 'root' && (
                <>
                  {/* 对齐 LibTV 的右键菜单：上传 / 保存到资产 / 添加节点 / 撤销重做 / 粘贴 */}
                  <button className="flex w-full items-center gap-2.5 px-3 py-2 text-left hover:bg-[var(--c-hover)]"
                          onClick={startUpload}>
                    <span className="text-[13px] text-[var(--c-fg)]">上传</span>
                  </button>
                  <button disabled title="（规划中）把选中内容保存为资产"
                          className="flex w-full cursor-not-allowed items-center gap-2.5 px-3 py-2 text-left opacity-40">
                    <span className="text-[13px] text-[var(--c-fg)]">保存到我的资产</span>
                  </button>
                  <button className="flex w-full items-center gap-2.5 px-3 py-2 text-left hover:bg-[var(--c-hover)]"
                          onClick={() => setMenuView('add')}>
                    <span className="text-[13px] text-[var(--c-fg)]">添加节点</span>
                  </button>
                  {/* ⚠️ 用户 2026-10-18：这里原来连着**两条**一模一样的分隔线
                     （重复粘贴留下的），「添加节点」和「撤销」之间显得很脏 → 只保留一条。 */}
                  <div className="my-1 h-px bg-[var(--c-border)]" />
                  <button className="flex w-full items-center gap-2.5 px-3 py-2 text-left hover:bg-[var(--c-hover)]"
                          onClick={() => { setMenu(null); undo() }}>
                    <span className="text-[13px] text-[var(--c-fg)]">撤销</span>
                    <span className="ml-auto text-[10.5px] text-[var(--c-fg-4)]">Ctrl+Z</span>
                  </button>
                  <button
                    disabled={histIdxRef.current >= historyRef.current.length - 1}
                    className={`flex w-full items-center gap-2.5 px-3 py-2 text-left ${histIdxRef.current >= historyRef.current.length - 1 ? 'cursor-not-allowed opacity-40' : 'hover:bg-[var(--c-hover)]'}`}
                    onClick={() => { setMenu(null); redo() }}>
                    <span className="text-[13px] text-[var(--c-fg)]">重做</span>
                    <span className="ml-auto text-[10.5px] text-[var(--c-fg-4)]">Ctrl+Y</span>
                  </button>
                  <div className="my-1 h-px bg-[var(--c-border)]" />
                  {/* ⚠️⚠️ 内部剪贴板为空时**不能禁用**（用户 2026-10-18）：
                     现在能读**系统剪贴板**了 —— 用户从别处复制一段文字/一张图过来，
                     这里必须可点，否则「右键粘贴读系统剪贴板」这条路径根本走不到。
                     灰色只在「内部没节点、且系统剪贴板也明确没有内容」时才显示。 */}
                  <button
                    className="flex w-full items-center gap-2.5 px-3 py-2 text-left hover:bg-[var(--c-hover)]"
                    onClick={() => { const m = menu; setMenu(null); pasteNodes(m ? { x: m.flowX, y: m.flowY } : undefined) }}>
                    <span className="text-[13px] text-[var(--c-fg)]">粘贴</span>
                    <span className="ml-auto text-[10.5px] text-[var(--c-fg-4)]">Ctrl+V</span>
                  </button>
                </>
              )}

              {menuView === 'add' && (() => {
                // 1:1 对齐 LibTV「添加节点」面板：
                //   标题 + 右上角搜索图标（点开才出现输入框）/ 线性图标列表 /
                //   Beta·NEW·模型标签 / 脚本与素材库带 > 箭头 / 底部「添加资源」
                const kw = nodeSearch.trim().toLowerCase()
                const hit = (s: string) => !kw || s.toLowerCase().includes(kw)

                const Row = ({ icon: Icon, label, tag, tagTone, arrow, disabled, onClick }: {
                  icon: typeof FileText; label: string; tag?: string
                  tagTone?: 'beta' | 'new' | 'model'; arrow?: boolean
                  disabled?: boolean; onClick?: () => void
                }) => (
                  <button
                    disabled={disabled}
                    onClick={onClick}
                    className={`flex w-full items-center gap-3 px-3.5 py-[7px] text-left ${
                      disabled ? 'cursor-not-allowed opacity-45' : 'hover:bg-[var(--c-hover)]'
                    }`}>
                    <Icon size={16} className={`shrink-0 ${disabled ? 'text-[var(--c-fg-5)]' : 'text-[var(--c-fg-2)]'}`} />
                    <span className={`text-[13.5px] ${disabled ? 'text-[var(--c-fg-4)]' : 'text-[var(--c-fg)]'}`}>{label}</span>
                    {tag && (
                      <span className={`rounded px-1.5 py-[1px] text-[10px] leading-4 ${
                        tagTone === 'new'
                          ? 'bg-[var(--c-info-bg)] text-[var(--c-accent-text)]'
                          : tagTone === 'model'
                            ? 'bg-[var(--c-info-bg)] text-[var(--c-accent-text)]'
                            : 'bg-[var(--c-surface-2)] text-[var(--c-fg-4)]'
                      }`}>{tag}</span>
                    )}
                    {tagTone === 'model' && <span className="text-[11px] text-amber-400">◆</span>}
                    {arrow && <ChevronRight size={14} className="ml-auto shrink-0 text-[var(--c-fg-5)]" />}
                  </button>
                )

                return (
                  <>
                    {/* 标题行：左「添加节点」，右搜索图标（点击就地变输入框） */}
                    <div className="flex items-center gap-2 px-3.5 pb-1.5 pt-2.5">
                      {searchOpen ? (
                        <input autoFocus value={nodeSearch}
                               onChange={(e) => setNodeSearch(e.target.value)}
                               onBlur={() => { if (!nodeSearch) setSearchOpen(false) }}
                               placeholder="搜索节点类型…"
                               className="min-w-0 flex-1 !py-1 text-[12.5px]" />
                      ) : (
                        <>
                          <span className="text-[11.5px] text-[var(--c-fg-5)]">添加节点</span>
                          <button className="ml-auto text-[var(--c-fg-4)] hover:text-[var(--c-fg-2)]"
                                  title="搜索" onClick={() => setSearchOpen(true)}>
                            <Search size={15} />
                          </button>
                        </>
                      )}
                    </div>

                    {/* 节点类型（顺序与 LibTV 一致，名称不带「节点」后缀） */}
                    <div className="pb-1">
                      {hit('文本') && <Row icon={FileText} label="文本"
                        onClick={() => { setMenu(null); addNodeSimple('text') }} />}
                      {hit('图片') && <Row icon={ImageIcon} label="图片"
                        onClick={() => { setMenu(null); addNodeSimple('image') }} />}
                      {hit('视频') && <Row icon={Film} label="视频"
                        onClick={() => { setMenu(null); addNodeSimple('video') }} />}
                      {hit('批量') && <Row icon={Table2} label="批量创作表"
                        onClick={() => { setMenu(null); addNodeSimple('batch-table') }} />}
                      {hit('智能剪辑') && <Row icon={Scissors} label="智能剪辑" tag="Beta" tagTone="beta" disabled />}
                      {hit('导演台') && <Row icon={Clapperboard} label="导演台" tag="NEW" tagTone="new" disabled />}
                      {hit('逐帧拉片') && <Row icon={ScanEye} label="逐帧拉片" tag="SD 2.5" tagTone="model" disabled />}
                      {hit('音频') && <Row icon={Music} label="音频"
                        onClick={() => { setMenu(null); addNodeSimple('audio') }} />}
                      {hit('脚本') && <Row icon={ScrollText} label="脚本" arrow
                        onClick={() => { setMenu(null); addNodeSimple('script') }} />}
                      {/* 素材库：hover 向右飞出子菜单（素材库 / 风格库）。
                          用纯 CSS group-hover，避免 JS state 反复触发导致闪烁。 */}
                      {hit('素材库') && (
                        <div className="group/lib relative">
                          <button className="flex w-full items-center gap-3 px-3.5 py-[7px] text-left group-hover/lib:bg-[var(--c-hover)]">
                            <LayoutGrid size={16} className="shrink-0 text-[var(--c-fg-2)]" />
                            <span className="text-[13.5px] text-[var(--c-fg)]">素材库</span>
                            <ChevronRight size={14} className="ml-auto shrink-0 text-[var(--c-fg-5)]" />
                          </button>
                          <div className="invisible absolute left-full top-0 z-[70] w-[168px] translate-x-1 overflow-hidden rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] py-1 pl-1 opacity-0 shadow-[var(--sh-node)] transition-[opacity,transform] duration-100 group-hover/lib:visible group-hover/lib:translate-x-0 group-hover/lib:opacity-100">
                            <button className="flex w-full items-center gap-2 px-3 py-2 text-left text-[13px] text-[var(--c-fg)] hover:bg-[var(--c-hover)]"
                                    onClick={() => { setMenu(null); setLibraryOpen(true) }}>
                              <FolderOpen size={14} className="text-[var(--c-warn)]" />素材库
                            </button>
                            <button className="flex w-full items-center gap-2 px-3 py-2 text-left text-[13px] text-[var(--c-fg)] hover:bg-[var(--c-hover)]"
                                    onClick={() => { setMenu(null); setStyleLibOpen(true); setLibraryOpen(false) }}>
                              <Palette size={14} className="text-[var(--c-accent)]" />风格库
                            </button>
                          </div>
                        </div>
                      )}
                    </div>

                    {/* 添加资源 */}
                    <div className="border-t border-[var(--c-border)] px-3.5 pb-1 pt-2 text-[11.5px] text-[var(--c-fg-5)]">添加资源</div>
                    {hit('上传') && <Row icon={Upload} label="上传"
                      onClick={() => { setMenu(null); uploadInputRef.current?.click() }} />}
                    {hit('生成历史') && <Row icon={History} label="从生成历史选择"
                      onClick={() => {
                        // ⚠️ 记住菜单位置：选中素材后节点插在这儿，而不是全挤到原点
                        libAnchorRef.current = menu
                          ? { x: menu.flowX, y: menu.flowY }
                          : rf.screenToFlowPosition({ x: window.innerWidth / 2, y: window.innerHeight / 2 })
                        setMenu(null)
                        setLibraryOpen(true)
                      }} />}
                  </>
                )
              })()}

            </div>
          </>
        )}

        {/* 拖拽期的流光：从上游节点 → 鼠标（用户 2026-10-18：
            「拖动圆形+加号的时候就应该出现流光粒子」） */}
        {/* 从框选组 ⊕ 起拖 → **每个成员各一条**流光线（用户 2026-10-22：
            「显示的是框选组里面全部的节点连线，不是单单一条线」） */}
        {dragFlow && dragFlow.groupMemberIds?.map((mid) => (
          <ConnectPendingLine
            key={mid}
            fromNodeId={mid}
            pointX={dragFlow.pointX}
            pointY={dragFlow.pointY}
            side={dragFlow.side}
          />
        ))}
        {dragFlow && !dragFlow.groupMemberIds && (
          <ConnectPendingLine
            fromNodeId={dragFlow.fromNodeId}
            pointX={dragFlow.pointX}
            pointY={dragFlow.pointY}
            side={dragFlow.side}
          />
        )}

        {/* 拉线松手后的添加节点窗口 */}
        {connectMenu && (
          /* 对齐 LibTV：拉线到空白松手，先出现一个蓝色「＋」，点它展开下游动作菜单（菜单在＋右侧）
             ⚠️ 用户 2026-10-18 报「松手后线丢了」—— 那条线是 React Flow 自己维持的**临时线**，
                松手即消失，而新节点要等点完菜单才建 → 中间这一小段"什么都没有"，
                看着就像白拉一趟。
                修法：**自己画一条从上游节点到松手点的虚线**，一直陪到用户选定动作。
                这样松手后线还在（指向未来的新节点位置），语义也说得通：
                「这条线即将连到你要创建的新节点」。*/
          <>
            {/* 松手位置到上游节点锚点的虚线（点菜单任意项、或点空白外即消失）。
                ⚠️⚠️ **从框选组 ⊕ 拉出来的 → 每个成员各一条**（用户 2026-10-22：
                   「拖的时候有三条线，松手弹菜单的时候只有一条，应该也是三条」）。
                   这里之前只画 `connectMenu.fromNodeId` 一条 → 松手瞬间塌成一条。 */}
            {connectMenu.groupMemberIds?.length
              ? connectMenu.groupMemberIds.map((m) => (
                  <ConnectPendingLine key={m} fromNodeId={m}
                                      pointX={connectMenu.pointX} pointY={connectMenu.pointY}
                                      side={connectMenu.side} />
                ))
              : <ConnectPendingLine fromNodeId={connectMenu.fromNodeId}
                                    pointX={connectMenu.pointX} pointY={connectMenu.pointY}
                                    side={connectMenu.side} />}
            {/* 「＋」按钮：白色描边圆圈 + 白色加号（用户 2026-10-18 提供参考图）。
                原来是蓝色实心圆（bg-accent），与节点端口的白色描边风格不一致。 */}
            <button
              className="connect-plus absolute z-40 flex h-9 w-9 items-center justify-center rounded-full"
              style={{ left: connectMenu.x - 18, top: connectMenu.y - 18 }}
              title="展开下游动作"
              onClick={() => setConnectMenu({ ...connectMenu, stage: 'menu' })}
            >
              <Plus size={16} />
            </button>
          </>
        )}

        {connectMenu && connectMenu.stage === 'menu' && (() => {
          // 根据上游节点类型生成「引用画布中的 N 个 X 节点」标题与可用动作
          const src = rf.getNodes().find((n) => n.id === connectMenu.fromNodeId)
          const typeLabel: Record<string, string> = { text: '文本', image: '图片', video: '视频', audio: '音频' }
          const srcLabel = typeLabel[src?.type || ''] || ''
          const title = `引用画布中的 ${srcLabel ? `1 个${srcLabel}` : '1 个'}节点`
          /* ⚠️⚠️ **视频节点的加号不能建图片节点**（用户 2026-10-20）：
             视频不产图，从视频的加号拉出来接图片生成没有意义。
             「左侧加号」（把已有图片连进视频）走的是另一条路径，不受影响。
             用户明确：**只禁用、不删除** —— 所以保留这一项，只把 run 摘掉让它变灰。
             判据用**来源节点类型**而不是端口左右：两个加号都没有 id
             （`PortHandle` 没传 id），且 React Flow 只允许从 source 端口起连。 */
          const fromVideo = src?.type === 'video'
          const actions: { key: string; label: string; icon: typeof FileText; run?: () => void; hint?: string }[] = [
            { key: 'text', label: '文本生成', icon: FileText, run: () => addNodeFromConnect('text') },
            { key: 'image', label: '图片生成', icon: ImageIcon,
              run: fromVideo ? undefined : () => addNodeFromConnect('image'),
              hint: fromVideo ? '视频节点不支持' : undefined },
            { key: 'video', label: '视频生成', icon: Film, run: () => addNodeFromConnect('video') },
            { key: 'audio', label: '配音', icon: Music, hint: '即将支持' },
            { key: 'script', label: '脚本生成', icon: ScrollText, hint: '即将支持' },
          ]
          return (
            <div className="absolute z-40 w-52 overflow-hidden rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] py-1.5 shadow-[var(--sh-panel)]"
                 style={{ left: Math.min(connectMenu.x + 34, (wrapper.current?.clientWidth || 9999) - 220), top: connectMenu.y - 12 }}>
              <div className="px-3 pb-1 pt-1.5 text-[11px] text-[var(--c-fg-5)]">{title}</div>
              {actions.map((a) => (
                <button key={a.key}
                        disabled={!a.run}
                        title={a.hint}
                        className={`flex w-full items-center gap-2.5 px-3 py-2 text-left ${a.run ? 'hover:bg-[var(--c-hover)]' : 'cursor-not-allowed opacity-40'}`}
                        /* ⚠️ 必须走 `closeConnectMenu()` 而不是 `setConnectMenu(null)`：
                           它会顺带删掉那个隐形 ghost 临时节点和它的连线。
                           直接置 null 会让 ghost 留在画布上（用户画布里堆了几十个），
                           连带「一键整理」把它们也排进去，把真实节点挤到一边。 */
                        onClick={() => { if (a.run) { closeConnectMenu(); a.run() } }}>
                  <a.icon size={14} className={`shrink-0 ${a.run ? 'text-[var(--c-accent)]' : 'text-[var(--c-fg-5)]'}`} />
                  <span className="text-[12.5px] text-[var(--c-fg)]">{a.label}</span>
                  {a.hint && <span className="ml-auto text-[10px] text-[var(--c-fg-6)]">{a.hint}</span>}
                </button>
              ))}
            </div>
          )
        })()}

        {/* 节点右键菜单（对齐 LibTV：评级 / 资产 / 复制 / 副本 / 删除等；未实现项如实禁用） */}
        {nodeCtxMenu && (() => {
          const m = nodeCtxMenu
          const item = (label: string, opts: { onClick?: () => void; kbd?: string; disabled?: boolean; hint?: string } = {}) => (
            <button
              key={label}
              disabled={opts.disabled}
              title={opts.hint}
              className={`flex w-full items-center gap-2.5 px-3 py-2 text-left ${opts.disabled ? 'cursor-not-allowed opacity-40' : 'hover:bg-[var(--c-hover)]'}`}
              onClick={() => { setNodeCtxMenu(null); opts.onClick?.() }}
            >
              <span className="text-[12.5px] text-[var(--c-fg)]">{label}</span>
              {opts.kbd && <span className="ml-auto text-[10.5px] text-[var(--c-fg-5)]">{opts.kbd}</span>}
            </button>
          )
          return (
            <>
              <div className="fixed inset-0 z-30" onClick={() => setNodeCtxMenu(null)}
                   onContextMenu={(e) => { e.preventDefault(); setNodeCtxMenu(null) }} />
              <div className="absolute z-40 w-52 overflow-hidden rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] py-1.5 shadow-[var(--sh-panel)]"
                   style={{
                     left: Math.min(m.x, (wrapper.current?.clientWidth || 9999) - 220),
                     top: Math.min(m.y, (wrapper.current?.clientHeight || 9999) - 340),
                   }}>
                {m.nodeType === 'image' && m.hasMedia && (
                  <div className="flex w-full cursor-default items-center gap-2.5 px-3 py-2 opacity-50" title="（规划中）">
                    <span className="text-[12.5px] text-[var(--c-fg)]">评级</span>
                    <span className="ml-auto flex gap-0.5 text-[var(--c-fg-6)]">
                      {[0, 1, 2, 3, 4].map((i) => <Star key={i} size={11} />)}
                    </span>
                  </div>
                )}
                {/* 组容器专属：解组（打散容器，子节点恢复独立）。其他节点类型不显示。 */}
                {m.nodeType === 'group' && item('解组（Ungroup）', {
                  onClick: () => ungroup(m.nodeId), kbd: 'Ctrl+Shift+G',
                })}
                {m.nodeType !== 'group' && item('Seedance 合规校验', { disabled: true, hint: '（规划中）' })}
                {item('保存到我的资产', m.hasMedia
                  ? { }
                  : { disabled: true, hint: '该节点没有媒体' })}
                {item('进入全景预览', { disabled: true, hint: '（规划中）' })}
                {item('创建主体', { disabled: true, hint: '（规划中）' })}
                <div className="my-1 h-px bg-[var(--c-border)]" />
                {item('复制节点', { onClick: () => selectAndCopy(m.nodeId), kbd: 'Ctrl+C' })}
                {/* 「复制图片」= **写进系统剪贴板**，不是下载文件。
                    以前这里调的是 downloadMedia（a.download + click），点了会弹「保存」；
                    下面原来还有一个功能重复的「复制到剪贴板」，现在合并成这一项。 */}
                {m.nodeType === 'image' && m.hasMedia && item('复制图片', { onClick: () => copyMediaToClipboard(m.mediaFileId!) })}
                {item('创建副本', { onClick: () => duplicateNode(m.nodeId), kbd: 'Ctrl+D' })}
                {/* ⚠️⚠️ 落点 = **右键位置**（nodeCtxMenu.flowX/flowY）；
                    原来调 `pasteNodes()` 不带坐标 → 节点粘在源位置+40（用户实测）。
                    ⚠️ 也不能在内部剪贴板为空时禁用：现在也能读**系统剪贴板**了。 */}
                {item('粘贴', {
                  onClick: () => pasteNodes(
                    m.flowX != null ? { x: m.flowX, y: m.flowY! } : undefined),
                  kbd: 'Ctrl+V',
                })}
                {item('删除', { onClick: () => deleteOneNode(m.nodeId), kbd: 'Del' })}
                {m.hasMedia && m.nodeType !== 'image' && item('复制到剪贴板', { onClick: () => copyMediaToClipboard(m.mediaFileId!) })}
              </div>
            </>
          )
        })()}

        {/* 切换画布操作方案后的临时提示（几秒后自动消失） */}
        {modeHint && (
          <div className="pointer-events-none absolute left-1/2 top-4 z-40 -translate-x-1/2 whitespace-nowrap rounded-lg border border-[var(--c-border)] bg-[var(--c-surface)] px-3.5 py-2 text-[12px] text-[var(--c-fg-2)] shadow-[var(--sh-node)]">
            {modeHint}
          </div>
        )}

        {/* 框选出的节点群（2026-10-17 对齐 LibTV）：
            · **细虚线空心框**（1px dashed、无半透明填充）—— 之前是 2px 粗虚线 + 蓝色填充，
              视觉上像「一大块选中块」，和 LibTV 完全不像；
            · **顶部居中一条工具条**（LibTV 的位置），选中数 / 对齐 / 一键整理 / 复制 / 删除；
            · **没有四个实心角点**（拖拽柄已移除）—— LibTV 也没有；
            · 框整体 pointer-events-none：点框内空白会落到 pane → 左键清空、右键保持框选。
            · ⚠️ 拖动过程中的选区矩形**不用这个框**，用 React Flow 原生
              `.react-flow__selection`（CSS transform 直驱，不经 React state，
              所以不会「框跟不上鼠标 / 一闪一闪」）。 */}
        {selGroup && groupBox && (
          <>
            <div ref={groupBoxRef}
                 className="pointer-events-none absolute z-20 rounded-xl border border-[var(--c-fg-4)]" />
            {/* ⚠️ 拖动整组的**热区**：虚线框自身（4px 边框）太细、很难按住，
                所以在框上盖一层只吃边框一圈的透明热区（内区不吃，
                免得挡住框内节点的正常操作）。
                框选组的 ⊕ 现在专供「拉线创建节点」（透明 Handle 接管命中），
                「拖动整组」挪到这里 —— 与 LibTV 的操作分区一致。
                ⚠️ 它是 groupBoxRef 的**兄弟**而非子元素（inset 相对定位参照物不同），
                所以位置由 place() 的 rAF 与框一起写。*/}
            <div ref={groupDragBandRef}
                 className="group-drag-band"
                 onPointerDown={(e) => beginGroupGripDrag(e)} />

            {/* ⚠️ 框选组两侧的 ⊕（**自绘**，不是 Handle）。
                按下即可「把整组一起拉出连线」——拖拽中每个成员各一条流光线。 */}
            {/* ⚠️⚠️ 必须用 **onPointerDownCapture**（React 的捕获阶段）：
                它在 root 的捕获阶段执行，**早于** React Flow 挂在 `.react-flow__pane`
                上的冒泡监听；在那里 stopPropagation 才能拦住 pane 的「点空白清选区」
                —— 否则按下 ⊕ 的瞬间框选就被结束（用户 2026-10-22：
                「我长按⊕ 直接结束框选了」）。
                ⚠️ 用普通 onPointerDown（冒泡）无效：pane 的监听先跑，clearSelection 已发生。 */}
            <div ref={groupLinkLRef} className="group-link" title="拉出连线（整组）"
                 onPointerDownCapture={(e) => {
                   e.stopPropagation(); e.preventDefault()
                   beginGroupLinkDrag(e.nativeEvent, 'left')
                 }}>
              <span className="group-link-cross" />
            </div>
            <div ref={groupLinkRRef} className="group-link" title="拉出连线（整组）"
                 onPointerDownCapture={(e) => {
                   e.stopPropagation(); e.preventDefault()
                   beginGroupLinkDrag(e.nativeEvent, 'right')
                 }}>
              <span className="group-link-cross" />
            </div>

            {/* 顶部居中工具条（LibTV 位置：框的正上方居中）。
                ⚠️ 这里**故意不写 left/top**：位置与缩放全部由上面的 rAF（placeZoomBar）写，
                React 一插手就会在拖拽时把晚一帧的旧坐标盖回去 = 「轻微跟不上」。
                也**不能用 `-translate-x-1/2`**：Tailwind v4 把它编译成独立的 `translate`
                属性，和 rAF 写的 `transform: scale()` 叠加 → 整条左移半个身位。 */}
            <div ref={groupBarRef}
                 className="canvas-float-bar nodrag nowheel pointer-events-auto absolute z-30 flex items-center gap-1 rounded-2xl border border-[var(--c-border)] bg-[var(--c-surface)] px-2 py-1.5 shadow-[var(--sh-panel)]"
                 onPointerDown={(e) => e.stopPropagation()}
                 onDoubleClick={(e) => e.stopPropagation()}
                 onWheel={(e) => e.stopPropagation()}>
              {/* 工具条：**只有 LibTV 那六个**，顺序与文案 1:1 对齐
                  （保存到资产 / 创建副本 / 打组 / 下载 / 添加到 Chat / 创建为 Skill）。
                  之前额外的「已选中 N / 对齐图标 / 一键整理 / 删除」全部移除。 */}
              <BarBtn icon={<Save size={18} />} label="保存到资产" kbd="Ctrl+S"
                      onClick={() => saveSelectionToAssets(selGroup)} />
              <BarBtn icon={<CopyIcon size={18} />} label="创建副本" kbd="Ctrl+D"
                      onClick={() => duplicateNodes(selGroup)} />
              <BarBtn icon={<Layers size={18} />} label="打组" kbd="Ctrl+G"
                      onClick={() => groupSelection(selGroup)} />
              <BarBtn icon={<Download size={18} />} label="下载"
                      onClick={() => downloadSelection(selGroup)} />
              <BarBtn icon={<MessageCircle size={18} />} label="添加到 Chat"
                      onClick={() => addSelectionToChat(selGroup)} />
              <BarBtn icon={<Sparkles size={18} />} label="创建为 Skill"
                      onClick={() => createSkillFromSelection(selGroup)} />
            </div>
          </>
        )}

        {/* 框选组的**虚拟节点**（承载左右两个 ⊕ 连线端口）。
            ⚠️ 必须渲染在 <ReactFlow> 内部：`<Handle>` 靠 useNodeId() 取所属节点，
               脱离节点直接抛 error010、连线手势触发不了（用户 2026-10-21
               「⊕ 要能拉线、连到框内全部节点」）。
            它没有自己的视觉，只提供两个贴到左右边缘的 Handle。 */}
        {/* ── 选中「组」时的工具条（LibTV 形态，2026-10-17 用户给图）────────
            顺序：圆点占位 | 网格▾ | 整组执行 | 添加到工具箱 | 转分镜组 | 解组 | 下载
            其中「整组执行 / 添加到工具箱 / 转分镜组」按用户要求**先做占位**，
            「解组」「下载」是真功能。 */}
        {selGroupNode && groupSelBox && (
          <div ref={selBarRef}
               className="canvas-float-bar nodrag nowheel pointer-events-auto absolute z-30 flex items-center gap-0.5 rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] px-2 py-1.5 shadow-[var(--sh-panel)]"
               onPointerDown={(e) => e.stopPropagation()}
               onDoubleClick={(e) => e.stopPropagation()}
               onWheel={(e) => e.stopPropagation()}>
            <span className="mr-1 h-4 w-4 shrink-0 rounded-full bg-[var(--c-fg)]" />
            <span className="mx-0.5 h-4 w-px shrink-0 bg-[var(--c-border)]" />
            <button className="nodrag flex items-center gap-1 rounded-lg px-1.5 py-1 text-[12px] text-[var(--c-fg-3)] transition hover:bg-[var(--c-hover)]"
                    title="组布局菜单（规划中）">
              <LayoutGrid size={15} />
              <ChevronRight size={11} className="-rotate-90" />
            </button>
            <span className="mx-0.5 h-4 w-px shrink-0 bg-[var(--c-border)]" />
            <BarBtn icon={<Play size={14} />} label="整组执行"
                    onClick={() => flashToast('整组执行：即将支持（会依次生成组内所有节点）')} />
            <BarBtn icon={<Box size={14} />} label="添加到工具箱"
                    onClick={() => flashToast('添加到工具箱：即将支持（会存成可复用模板）')} />
            <BarBtn icon={<ScanEye size={14} />} label="转分镜组"
                    onClick={() => flashToast('转分镜组：即将支持（会转成剧本分镜表）')} />
            <BarBtn icon={<UngroupIcon size={14} />} label="解组"
                    onClick={() => ungroup(selGroupNode.id)} />
            <span className="mx-0.5 h-4 w-px shrink-0 bg-[var(--c-border)]" />
            <BarBtn icon={<Download size={14} />} label="下载"
                    onClick={() => {
                      const kids = nodesRef.current.filter((n) => n.parentId === selGroupNode.id).map((n) => n.id)
                      kids.length ? downloadSelection(kids) : flashToast('这个组里还没有节点')
                    }} />
          </div>
        )}

        {/* 拖动对齐参考线。
            ⚠️ 必须在 `{selGroup && groupBox && …}` **外面**渲染：那个块只在框选时出现，
               而 classic（默认）模式不能框选 —— 参考线曾被放进去，导致**永远看不见**
               （用户报「参考线消失了」）。 */}
        {snapLines.map((line, i) => line.orientation === 'v' ? (
          <div key={i}
               className="snapline snapline-v pointer-events-none absolute bottom-0 top-0 z-20"
               style={{ left: line.pos }} />
        ) : (
          <div key={i}
               className="snapline snapline-h pointer-events-none absolute left-0 right-0 z-20"
               style={{ top: line.pos }} />
        ))}

        {/* 普通多选（Ctrl/⌘ 逐个点选）的对齐工具条。
            以前这条路径**完全没有 UI**：对齐只有框选才会出现，Ctrl 多选只能干看着。
            现在跟着选区浮出来，图标/顺序与框选面板完全一致（同一份 ALIGN_ITEMS）。 */}
        {pickBox && !marqueeDragging && (
          <div
            ref={pickBarRef}
            className="canvas-float-bar nodrag nowheel absolute z-30 flex items-center gap-0.5 rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] px-1.5 py-1 shadow-[var(--sh-panel)]"
            style={{
              // 340 ≈ 工具条实际宽度（8×24 图标 + 2 条分隔线 + 2 个方形按钮 + 计数 + 内边距），
              // 只用来做右侧越界保护，估大一点更安全（左对齐锚定，估大不会让条跑偏）
              left: Math.max(8, Math.min(pickBox.x, (wrapper.current?.clientWidth || 0) - 460)),
              // 默认贴在选区上方；上面顶到画布外时翻到选区下方，避免被裁掉半截
              top: pickBox.y >= 46 ? pickBox.y - 40 : pickBox.y + pickBox.h + 8,
            }}
            onPointerDown={(e) => e.stopPropagation()}
            onDoubleClick={(e) => e.stopPropagation()}
            onWheel={(e) => e.stopPropagation()}>
            {/* 与框选工具条**完全一致**的 LibTV 六项。
                ⚠️ 之前这里还留着旧的「8 个对齐图标 + 一键整理」，而这条路径是
                **Shift 点选 / Ctrl 多选**（pickBox）—— 用户长按 Shift 选节点时
                看到的还是老功能栏。现在两条路径统一。 */}
            <BarBtn icon={<Save size={14} />} label="保存到资产"
                    onClick={() => saveSelectionToAssets(pickedIds)} />
            <BarBtn icon={<CopyIcon size={14} />} label="创建副本"
                    onClick={() => duplicateNodes(pickedIds)} />
            <BarBtn icon={<Layers size={14} />} label="打组"
                    onClick={() => groupSelection(pickedIds)} />
            <BarBtn icon={<Download size={14} />} label="下载"
                    onClick={() => downloadSelection(pickedIds)} />
            <BarBtn icon={<MessageCircle size={14} />} label="添加到 Chat"
                    onClick={() => addSelectionToChat(pickedIds)} />
            <BarBtn icon={<Sparkles size={14} />} label="创建为 Skill"
                    onClick={() => createSkillFromSelection(pickedIds)} />
          </div>
        )}

        {/* 拖拽柄松手后弹出的功能菜单（锚定选区右下角 + 连线指引） */}
        {shiftMenu && (
          <>
            <div className="fixed inset-0 z-30" onClick={() => setShiftMenu(null)}
                 onContextMenu={(e) => { e.preventDefault(); setShiftMenu(null) }} />
            <svg className="pointer-events-none absolute inset-0 z-40" width="100%" height="100%">
              <line x1={shiftMenu.anchor.x} y1={shiftMenu.anchor.y}
                    x2={shiftMenu.x} y2={shiftMenu.y + 10}
                    stroke="var(--c-accent)" strokeWidth="1.5" strokeDasharray="5 4" />
              <circle cx={shiftMenu.anchor.x} cy={shiftMenu.anchor.y} r="3.5" fill="var(--c-accent)" />
            </svg>
            <div className="absolute z-50 w-56 overflow-hidden rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] py-1.5 shadow-2xl"
                 style={{ left: shiftMenu.x, top: shiftMenu.y }}>
              {(() => {
                // 标题：引用选中的 N 个图片节点 / N 个节点（对齐 LibTV）
                const kinds = new Set(shiftMenu.nodeIds.map((id) => rf.getNodes().find((n) => n.id === id)?.type).filter(Boolean))
                const kindLabel: Record<string, string> = { text: '文本', image: '图片', video: '视频', audio: '音频', script: '脚本' }
                const kind = kinds.size === 1 ? `${kindLabel[kinds.values().next().value as string] || ''}节点` : '节点'
                const act = (label: string, icon: ReactNode, run?: () => void, hint?: string) => (
                  <button
                    key={label}
                    disabled={!run}
                    title={hint}
                    className={`flex w-full items-center gap-2.5 px-3 py-2 text-left ${run ? 'hover:bg-[var(--c-hover)]' : 'cursor-not-allowed opacity-40'}`}
                    onClick={() => { if (run) { setShiftMenu(null); run() } }}
                  >
                    <span className="shrink-0 text-[var(--c-fg-3)]">{icon}</span>
                    <span className="text-[13px] text-[var(--c-fg)]">{label}</span>
                    {hint && <span className="ml-auto text-[10px] text-[var(--c-fg-6)]">即将支持</span>}
                  </button>
                )
                return (
                  <>
                    <div className="px-3 pb-1.5 pt-1 text-[12px] font-medium text-[var(--c-fg-2)]">
                      引用选中的 {shiftMenu.nodeIds.length} 个{kind}
                    </div>
                    {act('文本生成', <AlignLeft size={15} />, () => addNodeFromSelection('text', shiftMenu.nodeIds))}
                    {act('图片生成', <ImageIcon size={15} />, () => addNodeFromSelection('image', shiftMenu.nodeIds))}
                    {act('视频生成', <Film size={15} />, () => addNodeFromSelection('video', shiftMenu.nodeIds))}
                    {act('智能剪辑', <Scissors size={15} />, undefined, '规划中')}
                    {act('音频', <Volume2 size={15} />, undefined, '规划中')}
                    {act('脚本生成', <ScrollText size={15} />, () => addNodeFromSelection('script', shiftMenu.nodeIds))}
                    <div className="my-1 h-px bg-[var(--c-border)]" />
                    {/* 编组：把选中的节点装进一个自动适配的容器（Ctrl+G 同键） */}
                    <button
                      className="flex w-full items-center gap-2.5 px-3 py-2 text-left hover:bg-[var(--c-hover)]"
                      onClick={() => {
                        const ids = shiftMenu.nodeIds
                        setShiftMenu(null)
                        groupSelection(ids)
                      }}
                    >
                      <Layers size={15} className="shrink-0 text-[var(--c-accent)]" />
                      <span className="text-[13px] text-[var(--c-fg)]">创建组 / 打组</span>
                      <span className="ml-auto text-[10.5px] text-[var(--c-fg-5)]">Ctrl+G</span>
                    </button>
                    <button
                      className="flex w-full items-center gap-2.5 px-3 py-2 text-left hover:bg-[var(--c-hover)]"
                      onClick={() => {
                        const ids = shiftMenu.nodeIds
                        setShiftMenu(null)
                        clearSelection()
                        deleteNodesByIds(ids)
                      }}
                    >
                      <Trash2 size={15} className="shrink-0 text-[var(--c-danger)]" />
                      <span className="text-[13px] text-[var(--c-danger)]">
                        删除选中的 {shiftMenu.nodeIds.length} 个节点
                      </span>
                      <span className="ml-auto text-[10.5px] text-[var(--c-fg-5)]">Ctrl+Z 可恢复</span>
                    </button>
                  </>
                )
              })()}
            </div>
          </>
        )}
      </div>

      {/* 右：AI 对话栏。**常挂 DOM**（不按 sidebarOpen 条件渲染）：
          ① 打开/收起是「从 Dock 飞出去 / 落回 Dock」的过渡动画，卸载就看不到；
          ② 常挂 = 组件状态（输入框草稿、正在生成）不会被卸载清掉 ——
             收起只是收回到 Dock，不是关闭，回来还得是原样。
          位置/尺寸由 Sidebar 自己管（可拖动 + 可拉伸），这里只传开关。 */}
      <Sidebar canvasId={canvasId} open={sidebarOpen}
               onCollapse={() => setSidebarOpen(false)} />
      </div>
      {/* 删除确认（对齐 LibTV：标题 + 后果说明 + 取消 / 确定删除） */}
      {askConfirm.dialog()}
      {/* 设置弹窗已提到 App 全局渲染（主界面同样可用） */}
    </div>
  )
}
