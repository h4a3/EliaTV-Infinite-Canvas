// 四类画布节点：文本 / 图片 / 视频 / 音频
import { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Handle, Position, useEdges, useNodes, useReactFlow, useStore, type NodeProps } from '@xyflow/react'
import BatchTableNode from './BatchTableNode'
import SkillPickerPanel from './SkillPickerPanel'
import StoryboardWizard, { type SbwShot } from './StoryboardWizard'
import {
  AlertTriangle, ExternalLink, AlignLeft, FileText, Image as ImageIcon, Film, Music, Play, Plus, Trash2, Upload, Wand2, Video, ScanEye, Loader2, Sparkle,
  Search, FolderOpen, ChevronRight, PanelsTopLeft as PanelsIcon,
  Sparkles, Bot, ChevronDown, Maximize2, Languages, Zap, Images,
  UserRound, PanelsTopLeft, Hexagon, Sun, Grid3x3, RefreshCw, Layers,
  Grid2x2, Pencil, Move, Download, SquareDashed, Copy, Clapperboard,
  Tag, Palette, SlidersHorizontal, Box, BarChart3, Eye,
  Crop, Scaling, Smile, Lock, Square, Volume2, VolumeX, Pause, Minimize2, X,
} from 'lucide-react'
import { api, fileRaw } from '../api'
import {
  resolveClientOperation, submissionAcceptanceUnknown, writeSubmitMeta,
  SUBMIT_META, SUBMIT_STAGE_TEXT, UNKNOWN_HINT,
} from '../submitGuard'
import { CUT_EDGE_EVENT } from './FlowEdge'
import AnglePanel from './AnglePanel'
import { markModelUsed, recommendModel } from '../modelUsage'
import { useApp, IMAGE_MODELS, IMAGE_STYLES, imgModelLabel, VIDEO_MODELS, videoModelLabel, customModelLabel, type ImageModel } from '../store'
import { DEFAULT_SIZE, currentViewRect, findFreeSpot, nodeRect } from '../placement'
/* 生成进度中心（供 AI 对话栏读取）。
   ⚠️ 用**别名**导入：这些节点组件内部已经有 `genStart`（生图开始时间戳）、
     `genDone`/`genError` 等同前缀的局部标识，别名可避免大面积改名。 */
import {
  genStart as genStartTask,
  genProgress as genPushProgress,
  genDone as genFinishTask,
  genError as genFailTask,
  genDropNode as genDropTask,
} from '../genProgress'
import type { WorkbenchNodeData } from './types'

/** 当前画布 id（从地址栏 hash 取），任务要按画布归属 */
function canvasId(): string {
  return (window.location.hash.match(/#\/c\/([a-z0-9]+)/) || [])[1] || ''
}

/**
 * 按「目标比例 + 面积基准」算节点的显示尺寸。
 *
 * 为什么用面积守恒而不是固定高度/固定宽度：
 *   · 固定高度 320 → 9:21 竖图宽度只有 137px，窄到看不清；
 *     21:9 横图要撑到 747px，比默认节点宽一大截。
 *   · 固定宽度 → 9:21 高度 1354px，比画布一屏还高。
 * 面积守恒（AREA）能让任何比例下节点视觉体量基本一致，同时严格满足所选比例。
 * MIN/MAX 只是兜底，防止极端比例下算出过窄或过高的节点。
 */
const NODE_BASE_AREA = 580 * 320       // ≈ 默认图片节点面积
const NODE_MIN_SIDE = 180
const NODE_MAX_SIDE = 760

function sizeForRatio(ratio: string): { w: number; h: number } {
  const [rw, rh] = (ratio || '1:1').split(':').map(Number)
  const r = (Number.isFinite(rw) && Number.isFinite(rh) && rw > 0 && rh > 0)
    ? rw / rh : 1
  const w = Math.sqrt(NODE_BASE_AREA * r)
  const h = Math.sqrt(NODE_BASE_AREA / r)
  const clamp = (v: number) =>
    Math.round(Math.min(NODE_MAX_SIDE, Math.max(NODE_MIN_SIDE, v)))
  const cw = clamp(w), ch = clamp(h)
  // 夹取后比例会有偏差，用另一边补偿回来，保证严格满足目标比例
  if (cw !== w) return { w: cw, h: clamp(cw / r) }
  if (ch !== h) return { w: clamp(ch * r), h: ch }
  return { w: cw, h: ch }
}

/**
 * 自动新建节点时的落点：紧贴来源节点右侧、与其垂直居中，
 * 并且必须落在空白处、优先落在用户当前可视范围内。
 * （被占用时会小步挪动，所以不会离来源节点太远）
 */
function spotRightOf(rf: any, src: any, size: { w: number; h: number }) {
  const zoom = rf.getZoom() || 1
  const base = src?.position || { x: 200, y: 200 }
  const r = src ? nodeRect(src, zoom) : null
  const anchor = r
    ? { x: Math.round(r.x + r.w + 56), y: Math.round(r.y + r.h / 2 - size.h / 2) }
    : { x: Math.round(base.x + 56), y: Math.round(base.y) }
  return findFreeSpot(rf.getNodes(), anchor, size, zoom, currentViewRect(rf.getViewport()))
}

/** 新建「剧本」节点时预置的示例剧本（用户 2026-10-25 给的格式：
 *  《标题》+ 类型/时长/基调 + 【序幕】【第一幕】… 场景头 + 动作行）。
 *  只是**起手样例**，用户可以直接在节点里改写。 */
const SCRIPT_STARTER = `《雾港七号》
类型：悬疑 / 犯罪 / 短剧
时长建议：60–90 秒
基调：冷峻 × 潮湿雨夜 × 反转
【序幕】
【雾港 · 码头仓库 · 夜】
雨。铁皮屋顶被打得噼啪作响。
林砚（男，32岁）拎着工具箱站在卷帘门外。
门缝里透出一线黄光，忽明忽暗。
他抬手敲门。无人应答。
低头——门缝渗出一线暗红。
他的呼吸停了一拍。
【第一幕】
【仓库内部 · 夜】
林砚掀帘而入。
灯下一把空椅，绳索垂地，人不见了。
他蹲下，指尖沾到尚未干透的血。
身后传来金属摩擦声。
他猛然回头，只见自己的影子投在铁皮墙上。
影子比他的动作慢了半秒。`

/** 建一颗**上游文本节点**（放在脚本节点左侧，连线指向脚本节点），并选中它。
 *  用途：脚本节点空态点「剧本生成分镜脚本」时，先给用户一块正式的文本节点来写剧本，
 *  而不是塞在脚本节点下方那个小 composer 里（用户 2026-10-25：
 *  「点击后自动创建文本节点，而不是需要我输入」）。
 *  ⚠️ 幂等：已经连进来过一颗文本节点就直接选中它，不重复建。
 */
function spawnInputText(rf: any, toId: string, title: string, opts?: { select?: boolean }) {
  /* ⚠️ `select: false` 时不抢选中 —— 脚本节点必须保持选中，否则 composer 会被卸载，
     刚填进去的示例剧本和聚焦全都没了（用户 2026-10-25：示例要填进「对话框那一栏」）。 */
  const take = opts?.select !== false
  const existing = rf.getEdges()
    .filter((e: any) => e.target === toId)
    .map((e: any) => rf.getNode(e.source))
    .find((n: any) => n?.type === 'text')
  if (existing) {
    if (!take) return existing.id
    rf.setNodes((nds: any[]) => nds.map((n: any) => ({ ...n, selected: n.id === existing.id })))
    window.setTimeout(() => {
      const cur = rf.getNode(existing.id)
      if (!cur) return
      const r = nodeRect(cur, rf.getZoom() || 1)
      rf.setCenter(r.x + r.w / 2, r.y + r.h / 2, { zoom: rf.getZoom(), duration: 360 })
    }, 60)
    return existing.id
  }
  const target = rf.getNode(toId)
  const zoom = rf.getZoom() || 1
  const tr = target ? nodeRect(target, zoom) : null
  const size = DEFAULT_SIZE.text
  const anchorPos = tr
    ? { x: Math.round(tr.x - size.w - 96), y: Math.round(tr.y + tr.h / 2 - size.h / 2) }
    : { x: (target?.position?.x || 200) - size.w - 96, y: target?.position?.y || 200 }
  const spot = findFreeSpot(rf.getNodes(), anchorPos, size, zoom, currentViewRect(rf.getViewport()))
  const newId = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
  const newNode = {
    id: newId, type: 'text', position: spot,
    selected: take,
    /* ⚠️ `touched: true` → 按「自己编写内容」的成品态渲染（用户 2026-10-25：
       「新建的是自己编写内容的文本节点」）。空态那张卡片（居中图标）就是这个分支。 */
    /* ⚠️ 示例剧本**写进这颗文本节点**（用户 2026-10-25 最终确认：
       「示例剧本填进文本节点」）。节点是「自己编写内容」态，正文左对齐直接可编辑。 */
    data: { title, content: SCRIPT_STARTER, fileId: null,
            meta: { touched: true }, width: null, height: null },
  }
  /* ⚠️ 连线必须走 `type: 'flow'` —— 这是画布自己的连线样式（用户 2026-10-25：
     「脚本节点连线还是旧样式，做成新样式」）。之前写 `animated: true` 没给 type，
     落到默认贝塞尔虚线，和画布其它线不一样。 */
  const newEdge = {
    id: `xy-edge__${newId}-${toId}`, source: newId, target: toId,
    sourceHandle: null, targetHandle: null, type: 'flow',
  }
  rf.setNodes((nds: any[]) => take
    ? [...nds.map((n: any) => ({ ...n, selected: false })), newNode]
    : [...nds, newNode])
  rf.setEdges((eds: any[]) => [...eds, newEdge])
  window.setTimeout(() => {
    try {
      rf.setCenter(spot.x + size.w / 2, spot.y + size.h / 2, { zoom: rf.getZoom(), duration: 420 })
    } catch { /* 忽略 */ }
  }, 60)
  return newId
}

/** 建一个新文本节点、连到本节点，并把视口平滑移到它身上（避免"生成完找不到"） */
function spawnLinkedText(rf: any, fromId: string, content: string,
                        opts?: { title?: string; touched?: boolean }) {
  const currentNode = rf.getNodes().find((n: any) => n.id === fromId)
  const spot = spotRightOf(rf, currentNode, DEFAULT_SIZE.text)
  const newId = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
  const newNode = {
    id: newId,
    type: 'text',
    position: spot,
    data: {
      title: opts?.title || '', content, fileId: null,
      /* ⚠️ `fromAI` 是**必须**的标记：正文是 AI 产出的成品，不是用户的草稿。
         文本节点靠它决定「要不要在下方挂那个继续对话的 composer」——
         AI 生成的节点不该再出现（用户要求：反推生成的文本节点属于
         「自己编写内容」内容，不应该再出现那个对话栏）。没有标记就分不出来了。
         ⚠️ `touched` 走另一条语义：这颗节点的正文是**用户/脚本节点给的脚本原文**，
            不是 AI 生成物 —— 用 `touched` 才会按「自己编写内容」的成品态渲染。 */
       meta: opts?.touched ? { touched: true } : { fromAI: true },
      width: null, height: null,
    },
  }
  const newEdge = {
    id: `xy-edge__${fromId}-${newId}`,
    source: fromId,
    target: newId,
    sourceHandle: null,
    targetHandle: null,
    type: 'flow',      // 与画布其它连线同一套样式（见 spawnInputText 的说明）
  }
  rf.setNodes((nds: any[]) => [...nds, newNode])
  rf.setEdges((eds: any[]) => [...eds, newEdge])
  // 生成完立刻把新节点移到视口中央（zoom 不变）
  window.setTimeout(() => {
    try {
      rf.setCenter(spot.x + DEFAULT_SIZE.text.w / 2, spot.y + DEFAULT_SIZE.text.h / 2,
                   { zoom: rf.getZoom(), duration: 420 })
    } catch { /* 忽略 */ }
  }, 60)
  return newId
}

/** 模型图标（LibTV 每个模型左侧的方块图标） */
/** GPT / OpenAI 标志：六片旋转椭圆花瓣交织，描边风格与其它图标一致 */
function GptMark({ size = 15 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none"
         stroke="currentColor" strokeWidth={1.35} strokeLinecap="round">
      <g transform="translate(12 12)">
        {[0, 60, 120, 180, 240, 300].map((deg) => (
          <ellipse key={deg} cx="0" cy="-4.6" rx="2.7" ry="6.2"
                   transform={`rotate(${deg})`} />
        ))}
      </g>
    </svg>
  )
}

/** 按模型名猜图标：Seedance / GPT 等各有品牌图标，其余按关键词落到通用图标 */
function guessIcon(name: string): ImageModel['icon'] {
  const n = (name || '').toLowerCase()
  if (n.includes('gpt') || n.includes('openai')) return 'gpt'
  if (n.includes('seedance')) return 'video'
  if (n.includes('flux')) return 'wand'
  if (n.includes('nano') || n.includes('banana')) return 'cube'
  if (n.includes('seedream') || n.includes('doubao') || n.includes('豆包')) return 'spark'
  if (n.includes('sdxl') || n.includes('sd3') || n.startsWith('sd')) return 'bars'
  if (n.includes('ideogram') || n.includes('mj') || n.includes('midjourney')) return 'eye'
  if (n.includes('deepseek')) return 'bars'
  if (n.includes('agnes')) return 'wand'
  if (n.includes('claude') || n.includes('gpt')) return 'gpt'
  return 'bolt'
}

function ModelIcon({ k, name }: { k?: ImageModel['icon']; name?: string }) {
  const cls = 'model-ico'
  // 传了 name 就按模型名自动判定（外接模型没有预设 icon）
  const key = name ? guessIcon(name) : k
  switch (key) {
    case 'wand':   return <span className={cls}><Wand2 size={15} /></span>
    case 'cube':   return <span className={cls}><Box size={15} /></span>
    case 'bars':   return <span className={cls}><BarChart3 size={15} /></span>
    case 'eye':    return <span className={cls}><Eye size={15} /></span>
    case 'bolt':   return <span className={cls}><Zap size={15} /></span>
    // GPT / OpenAI：六瓣花标志（简化描边）
    case 'gpt':    return <span className={cls}><GptMark size={15} /></span>
    // Seedance（豆包视频）：胶片/放映
    case 'video':  return <span className={cls}><Clapperboard size={15} /></span>
    default:       return <span className={cls}><Sparkles size={15} /></span>
  }
}

/** 生图模型选择面板（1:1 对齐 LibTV：图标块 + 名称 + 说明 + 耗时徽章，选中项高亮） */
function ModelPicker({ value, onChange, onClose }: {
  value: string
  onChange: (v: string) => void
  onClose: () => void
}) {
  // 外接模型：设置 →「模型与账号 → 外接模型」里添加的（豆包之外的自接 API）
  // 图片节点只显示「生图用途」的模型（kind==='image'），对话/视频模型不该出现在生图下拉里
  const [custom, setCustom] = useState<{ id: string; name: string; model: string; kind: string }[]>([])
  useEffect(() => {
    api.get('/api/custom-models')
      .then((r: any) => setCustom((r.models || []).filter((m: any) => m.kind === 'image')))
      .catch(() => setCustom([]))
  }, [])

  return (
    <div className="model-panel nodrag nowheel" onDoubleClick={(e) => e.stopPropagation()}>
      {IMAGE_MODELS.map((m) => (
        <button key={m.value} className={`model-item ${value === m.value ? 'active' : ''}`}
                onClick={(e) => { e.stopPropagation(); onChange(m.value); onClose() }}>
          <ModelIcon k={m.icon} />
          <span className="model-txt">
            <b>{m.label}</b>
            {value === m.value && m.desc && <i>{m.desc}</i>}
          </span>
          {m.secs && <span className="model-secs">{m.secs}</span>}
        </button>
      ))}
      {custom.length > 0 && (
        <>
          <div className="model-group">外接模型（自接 API）</div>
          {custom.map((m) => {
            const v = `custom:${m.id}`
            return (
              <button key={m.id} className={`model-item ${value === v ? 'active' : ''}`}
                      onClick={(e) => { e.stopPropagation(); onChange(v); onClose() }}>
                <ModelIcon name={m.model || m.name} />
                <span className="model-txt">
                  <b>{m.name || m.model}</b>
                  {value === v && <i>{m.model}</i>}
                </span>
                <span className="model-secs">外接</span>
              </button>
            )
          })}
        </>
      )}
    </div>
  )
}

/**
 * 参考行悬停预览的**弹出方向**：默认往上弹（预览盖在参考行上方），
 * 但节点在画布上方、上方空间不够时预览会被推出视口 → 用户表现为
 * 「鼠标靠近没反应」（实际弹了，只是看不见）。
 * 节点/画布一动就得重算，所以订阅 React Flow 的视口矩阵。
 *
 * ⚠️ 判断的是「**真正放得下**」而不是「够不够」：
 *   上方要放下 h + gap，且整块都在视口内（top>=8）才算 up；
 *   否则一律向下弹 —— 下方有 .node-composer 的底部参数行撑着，
 *   空间总比上方充裕。
 *
 * @param rowEl  .ref-row 元素（预览挂在它身上，absolute 定位基准）
 * @param size   预览尺寸 {w,h}，用来判断上方空间够不够
 * @param gap    与参考行的间距，和 CSS 里的 8px 保持一致
 * @returns      'up' | 'down'，直接拼给 className
 */
function useRefZoomFlip(rowEl: HTMLElement | null, size: { w: number; h: number }, gap = 8) {
  const vpTransform = useStore((st) => st.transform)
  const [dir, setDir] = useState<'up' | 'down'>('up')
  useLayoutEffect(() => {
    if (!rowEl) return
    const calc = () => {
      const r = rowEl.getBoundingClientRect()
      const roomAbove = r.top - gap - size.h
      setDir(roomAbove >= 8 ? 'up' : 'down')
    }
    calc()
    window.addEventListener('resize', calc)
    window.addEventListener('scroll', calc, true)
    const t = setTimeout(calc, 0)
    const ro = new ResizeObserver(calc)
    ro.observe(rowEl)
    return () => {
      window.removeEventListener('resize', calc)
      window.removeEventListener('scroll', calc, true)
      clearTimeout(t); ro.disconnect()
    }
  }, [rowEl, size.w, size.h, gap, vpTransform])
  return dir
}

/**
 * 把弹层挂到 body 上并按锚点元素定位。
 *
 * 为什么不用 absolute：.node-composer 上有 overflow:hidden（为了保证底部
 * 参数行永远可见），任何向上弹出的子元素都会被裁掉。用 fixed + 直接算
 * 视口坐标可以绕开所有裁剪上下文，画布缩放/滚动都不影响。
 *
 * flip: 下方空间不够时自动翻到锚点上方；并做视口夹取，不让菜单出屏。
 */
function useAnchoredPopup(
  open: boolean, anchor: HTMLElement | null,
  opts?: { gap?: number; minWidth?: number; onOutside?: () => void },
) {
  /* 画布缩放/平移不会触发 window 的 scroll 事件，但锚点（节点里的 composer）位置会变。
     订阅 React Flow 的视口矩阵，变了就重新定位弹层 —— 否则缩放画布后弹层会**留在原地**，
     和锚点对不上（用户 18:46 报的「面板位置 bug」）。 */
  const vpTransform = useStore((st) => st.transform)
  const [style, setStyle] = useState<React.CSSProperties>({ display: 'none' })
  const ref = useRef<HTMLDivElement | null>(null)
  const gap = opts?.gap ?? 6
  const minWidth = opts?.minWidth ?? 250

  useEffect(() => {
    if (!open || !anchor) { setStyle({ display: 'none' }); return }
    const place = () => {
      const r = anchor.getBoundingClientRect()
      const vh = window.innerHeight, vw = window.innerWidth
      const h = ref.current?.offsetHeight ?? 0
      const w = ref.current?.offsetWidth ?? minWidth
      // 优先放上方；上方放不下才放下方
      const above = r.top - gap - h
      const top = above >= 8 ? above : Math.min(r.bottom + gap, Math.max(8, vh - h - 8))
      const left = Math.max(8, Math.min(r.left, Math.max(8, vw - w - 8)))
      /* ⚠️ 值没变就**原样返回** → React 直接 bail out、不重渲染。
         （下面要按帧连续重定位，不 bail out 的话每帧都重渲染整个节点树） */
      setStyle((prev) => (
        prev.position === 'fixed' && prev.left === left && prev.top === top
          && prev.minWidth === minWidth
          ? prev
          : { position: 'fixed', top, left, minWidth }))
    }
    place()
    // 画布缩放/平移会改变锚点位置，所以监听滚动与窗口变化重算
    window.addEventListener('scroll', place, true)
    window.addEventListener('resize', place)
    const t = setTimeout(place, 0)   // 首帧高度才量得准
    // 内容是异步来的（面板要等素材库接口回来才长高），尺寸变了要**重新定位**，
    // 否则第一次按「空面板高度」算的位置会容不下真实高度、溢出屏幕。
    const ro = new ResizeObserver(place)
    if (ref.current) ro.observe(ref.current)
    /* ⚠️⚠️⚠️ **画布缩放是「CSS transition 动画」，不是瞬移**（2026-10-25 修）。
       React Flow v12：store 里的 `transform` **一次**就变成最终值，
       但 DOM 的 transform 要花 ~200ms 才**动**过去（CSS transition）。
       → 只在 transform 变化时 place() 一次，量到的是**动画开始那一刻**的位置；
         动画结束后锚点已经移走，面板就留在原地（实测差 102px，缩放后点不准）。
       ✅ 所以视口变化后要**连续 place 一小段时间**，跟完这段动画。 */
    let raf = 0
    const follow = () => {
      const t0 = performance.now()
      const step = () => {
        place()
        if (performance.now() - t0 < 420) raf = requestAnimationFrame(step)
      }
      raf = requestAnimationFrame(step)
    }
    follow()
    return () => {
      window.removeEventListener('scroll', place, true)
      window.removeEventListener('resize', place)
      clearTimeout(t)
      ro.disconnect()
      cancelAnimationFrame(raf)
    }
    // vpTransform 变化 = 画布缩放/平移 → 重算位置
  }, [open, anchor, vpTransform, gap, minWidth])

  // 点外部关闭（菜单本体在 body 上，用 ref 判断）
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      const t = e.target as HTMLElement
      if (ref.current?.contains(t)) return
      if (t.closest?.('.engine-pill')) return   // 点胶囊本身由它自己 toggle
      if (opts?.onOutside) { opts.onOutside(); return }
      window.dispatchEvent(new CustomEvent('engine-menu:close'))
    }
    window.addEventListener('mousedown', onDown)
    return () => window.removeEventListener('mousedown', onDown)
  }, [open, opts?.onOutside])

  return { ref, style }
}

/** 引擎下拉的菜单内容（两处共用：节点内 composer + 全屏弹窗） */
function EngineMenuBody({ visionEngine, chatModels, onPick }: {
  visionEngine: string
  chatModels: { id: string; name: string; model: string }[]
  onPick: (v: string) => void
}) {
  return (
    <>
      <button className={`engine-item ${visionEngine === 'doubao' ? 'active' : ''}`}
              onClick={(e) => { e.stopPropagation(); onPick('doubao') }}>
        <span className="engine-ico"><Sparkles size={16} /></span>
        <span className="engine-txt">
          <b>豆包识图</b>
          <i>多模态识图 · 多图一次产出</i>
        </span>
        <span className="engine-badge">15s</span>
      </button>
      <button className={`engine-item ${visionEngine === 'deepseek' ? 'active' : ''}`}
              onClick={(e) => { e.stopPropagation(); onPick('deepseek') }}>
        <span className="engine-ico ds"><Bot size={16} /></span>
        <span className="engine-txt">
          <b>DeepSeek</b>
          <i>API 接入 · 图片随消息发送</i>
        </span>
        <span className="engine-badge">10s</span>
      </button>
      {chatModels.length > 0 && (
        <>
          <div className="model-group">外接对话模型（自接 API）</div>
          {chatModels.map((m) => {
            const v = `custom:${m.id}`
            return (
              <button key={m.id} className={`engine-item ${visionEngine === v ? 'active' : ''}`}
                      onClick={(e) => { e.stopPropagation(); onPick(v) }}>
                <ModelIcon name={m.model || m.name} />
                <span className="engine-txt">
                  <b>{m.name || m.model}</b>
                  <i>{m.model} · 外接</i>
                </span>
              </button>
            )
          })}
        </>
      )}
    </>
  )
}

/** 生图参数里的可用比例（LibTV 参数面板「比例」组的全部选项） */
// 比例与 LibTV 官方一致（抓 liblib.tv 配置面板 JSON 得出）：
//   ratio.enum = ["auto","1:1","9:16","16:9","3:4","4:3","3:2","2:3"]，default "16:9"
const IMG_RATIOS = ['16:9', '9:16', '1:1', '4:3', '3:4', '3:2', '2:3'] as const
const IMG_QUALITIES = ['低画质', '标准画质', '高画质', '超高画质', '极致画质']
const IMG_CLARITIES = ['1K', '2K', '4K']
const IMG_BACKGROUNDS = ['自动', '保留背景', '透明背景']
const IMG_COUNTS = [1, 2, 4]

/** 比例图标：按真实宽高比画一个小矩形（LibTV 每个比例前面都有） */
function RatioGlyph({ r }: { r: string }) {
  const [w, h] = r.split(':').map(Number)
  const MAX = 16
  const scale = MAX / Math.max(w, h)
  return (
    <span className="ratio-glyph">
      <span style={{ width: `${Math.max(3, w * scale)}px`, height: `${Math.max(3, h * scale)}px` }} />
    </span>
  )
}

/** 一行可单选的参数按钮组 */
function ParamRow<T extends string | number>({ label, options, value, onChange, glyph }: {
  label: string
  options: readonly T[]
  value: T
  onChange: (v: T) => void
  glyph?: boolean
}) {
  return (
    <div>
      <div className="param-label">{label}</div>
      <div className="param-grid" style={{ gridTemplateColumns: `repeat(${Math.min(glyph ? 5 : 3, options.length)}, minmax(0, 1fr))` }}>
        {options.map((o) => (
          <button key={String(o)} className={`param-btn ${value === o ? 'active' : ''}`}
                  onClick={(e) => { e.stopPropagation(); onChange(o) }}>
            {glyph && <RatioGlyph r={String(o)} />}
            <span>{String(o)}{typeof o === 'number' ? '张' : ''}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

/** 生图参数面板（1:1 对齐 LibTV：五组参数，画质 / 清晰度 / 背景 / 比例 / 数量） */
/** 视频参数面板（1:1 对齐 LibTV 截图）：比例宫格 / 清晰度 / 时长滑杆 /
 *  生成音频 / 生成数量 五组，带标题分区。 */
function VidParamPanel(p: {
  ratio: string; setRatio: (v: string) => void
  clarity: string; setClarity: (v: string) => void
  duration: number; setDuration: (v: number) => void
  withAudio: boolean; setWithAudio: (v: boolean) => void
  genCount: number; setGenCount: (v: number) => void
  maxDuration: number
  onClose: () => void
}) {
  const RATIOS = [['Auto', 'auto'], ['16:9', '16:9'], ['4:3', '4:3'],
    ['1:1', '1:1'], ['3:4', '3:4'], ['9:16', '9:16'], ['21:9', '21:9']]
  const CLARITIES = ['480P', '720P', '1080P', '4K']
  return (
    <div className="vid-param nodrag nowheel" onDoubleClick={(e) => e.stopPropagation()}>
      <div className="vp-sec">
        <div className="vp-title">比例</div>
        <div className="vp-ratio-grid">
          {RATIOS.map(([label, v]) => (
            <button key={v}
                    className={`vp-ratio ${p.ratio === v ? 'active' : ''}`}
                    onClick={(e) => { e.stopPropagation(); p.setRatio(v) }}>
              <span className="vp-ratio-box"
                    style={v === 'auto' ? undefined : ratioBoxStyle(v)} />
              <span className="vp-ratio-label">{label}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="vp-sec">
        <div className="vp-title">清晰度</div>
        <div className="vp-grid-2">
          {CLARITIES.map((c) => (
            <button key={c}
                    className={`vp-opt ${p.clarity === c ? 'active' : ''}`}
                    onClick={(e) => { e.stopPropagation(); p.setClarity(c) }}>{c}</button>
          ))}
        </div>
      </div>

      <div className="vp-sec">
        <div className="vp-title">视频时长</div>
        <div className="flex items-center gap-2">
          {/* 4-30 秒（用户要求统一范围；后端 DURATION_CHOICES 与之对齐，min 写 4 免得拖到 3 秒被拒） */}
          <input type="range" min={4} max={p.maxDuration} value={p.duration}
                 onChange={(e) => p.setDuration(Number(e.target.value))}
                 /* ⚠️ `--p` = 已选比例，自绘 track 用它把「已选 / 未选」两段分开配色。
                    纯 CSS 读不到 input 的当前值，只能由 JS 显式写进来
                    （用户 2026-10-21：原来整条线用 --c-border-strong，在纯黑主题下看不见）。 */
                 style={{ ['--p' as string]:
                   `${Math.max(0, Math.min(100,
                     ((p.duration - 4) / Math.max(1, p.maxDuration - 4)) * 100))}%` } as any}
                 className="nodrag nowheel vp-range flex-1" />
          <span className="vp-num">{p.duration}</span>
          <span className="text-[11px] text-[var(--c-fg-4)]">s</span>
        </div>
      </div>

      <div className="vp-sec">
        <div className="vp-title">生成音频</div>
        <div className="vp-grid-2">
          <button className={`vp-opt ${p.withAudio ? 'active' : ''}`}
                  onClick={(e) => { e.stopPropagation(); p.setWithAudio(true) }}>开启</button>
          <button className={`vp-opt ${!p.withAudio ? 'active' : ''}`}
                  onClick={(e) => { e.stopPropagation(); p.setWithAudio(false) }}>关闭</button>
        </div>
      </div>

      <div className="vp-sec">
        <div className="vp-title">生成数量</div>
        <div className="vp-grid-3">
          {[1, 2, 4].map((n) => (
            <button key={n}
                    className={`vp-opt ${p.genCount === n ? 'active' : ''}`}
                    onClick={(e) => { e.stopPropagation(); p.setGenCount(n) }}>{n}个</button>
          ))}
        </div>
      </div>
    </div>
  )
}

/** 按比例算出小矩形的宽高（LibTV 截图里每个比例上方有个对应形状的方框） */
function ratioBoxStyle(v: string): React.CSSProperties {
  const [a, b] = v.split(':').map(Number)
  const MAX = 22
  const k = Math.max(a, b)
  return { width: `${Math.round((a / k) * MAX)}px`, height: `${Math.round((b / k) * MAX)}px` }
}

/** 视频生成模式菜单（1:1 对齐 LibTV 截图 2）：
 *  文生视频 / 全能参考 / 图生视频 / 首尾帧 / 图片参考 */
/* ⚠️ **5 项、顺序与 LibTV 完全一致**（用户 2026-10-22 给了展开态的截图）：
     文生视频 / 全能参考 / 图生视频 / 首尾帧 / 图片参考
   其中「文生视频 / 图生视频」照截图做成**灰色不可点**（`disabled`）；
   「全能参考 / 图片参考」打开参考图面板；「首尾帧」走首尾帧预设（建组）。
   `action` 为空 = 纯禁用项。 */
const VID_MODES: {
  key: string; label: string; Icon: typeof Film
  action?: 'openRef'
}[] = [
  { key: 't2v', label: '文生视频', Icon: Film },
  { key: 'omni', label: '全能参考', Icon: Sparkles, action: 'openRef' },
  { key: 'i2v', label: '图生视频', Icon: ImageIcon },
  { key: 'firstlast', label: '首尾帧', Icon: Images },
  { key: 'imgref', label: '图片参考', Icon: Images, action: 'openRef' },
]

/* ⚠️⚠️ **各生成方式对连线数量的要求**（用户 2026-10-22 明确给定）：
     · 文生视频  → 无要求（**默认方式**）
     · 全能参考  → 连接的 图片/视频 节点 **1~15** 个
     · 图生视频  → 连接的 图片 节点 **至少 1** 个
     · 首尾帧    → 连接的 图片 节点 **1~2** 个
     · 图片参考  → 连接的 图片 节点 **1~9** 个
   判据是**连线的节点个数**（不看节点里有没有内容）。 */
const VID_MODE_RULES: Record<string, (img: number, vid: number) => boolean> = {
  t2v:       () => true,
  omni:      (i, v) => { const n = i + v; return n >= 1 && n <= 15 },
  i2v:       (i) => i >= 1,
  firstlast: (i) => i >= 1 && i <= 2,
  imgref:    (i) => i >= 1 && i <= 9,
}
function VidModeMenu({ mode, setMode, onClose, onAction, modeOk }:
{ mode: string; setMode: (v: string) => void; onClose: () => void
  onAction?: (key: string) => void
  /** 每个模式当前是否可用（按连线数量判断，见 VID_MODE_RULES） */
  modeOk?: Record<string, boolean> }) {
  return (
    <div className="vid-mode nodrag nowheel" onDoubleClick={(e) => e.stopPropagation()}>
      <div className="vm-title">视频生成模式</div>
      {VID_MODES.map(({ key, label, Icon, action }) => {
        const disabled = modeOk ? !modeOk[key] : false
        return (
        <button key={key}
                disabled={disabled}
                title={disabled ? '当前连线数量不满足该方式的要求' : undefined}
                className={`vm-item ${mode === key ? 'active' : ''}${disabled ? ' disabled' : ''}`}
                onClick={(e) => {
                  e.stopPropagation()
                  if (disabled) return
                  setMode(key)
                  onClose()
                  if (action && onAction) onAction(action)
                }}>
          <Icon size={15} strokeWidth={1.9} className="shrink-0" />
          <span className="truncate">{label}</span>
        </button>
        )
      })}
    </div>
  )
}

/** 视频模型列表（1:1 对齐 LibTV 截图 3）：图标块 + 名称(+钻石/描述) + 右侧耗时徽章 */
function VidModelList({ value, onChange, onClose, ext }:
{ value: string; onChange: (v: string) => void; onClose: () => void
  ext: { id: string; name: string; model: string }[] }) {
  const rows = [
    ...VIDEO_MODELS.map((m) => ({ v: m.value, label: m.label, secs: m.secs, vip: m.vip, desc: m.desc })),
    ...ext.map((m) => ({ v: `custom:${m.id}`, label: m.name || m.model, secs: '' as string,
      vip: false, desc: '' })),
  ]
  return (
    <div className="vid-mlist nodrag nowheel" onDoubleClick={(e) => e.stopPropagation()}>
      {rows.map((m) => (
        <button key={m.v} className={`vml-item ${value === m.v ? 'active' : ''}`}
                onClick={(e) => { e.stopPropagation(); onChange(m.v); onClose() }}>
          <span className="vml-ico"><ModelIcon name={m.label} /></span>
          <span className="min-w-0 flex-1">
            <b className="truncate text-[12.5px] font-medium">{m.label}</b>
            {m.desc && <i className="mt-0.5 block truncate text-[10.5px] not-italic text-[var(--c-fg-4)]">{m.desc}</i>}
          </span>
          {m.secs && <span className="vml-secs">{m.secs}</span>}
        </button>
      ))}
    </div>
  )
}

function ParamPanel(p: {
  quality: string; setQuality: (v: string) => void
  clarity: string; setClarity: (v: string) => void
  bgMode: string; setBgMode: (v: string) => void
  ratio: string; setRatio: (v: string) => void
  genCount: number; setGenCount: (v: number) => void
  onClose: () => void
}) {
  return (
    <div className="param-panel nodrag nowheel" onDoubleClick={(e) => e.stopPropagation()}>
      <ParamRow label="画质" options={IMG_QUALITIES} value={p.quality} onChange={p.setQuality} />
      <ParamRow label="清晰度" options={IMG_CLARITIES} value={p.clarity} onChange={p.setClarity} />
      <ParamRow label="背景" options={IMG_BACKGROUNDS} value={p.bgMode} onChange={p.setBgMode} />
      <ParamRow label="比例" options={IMG_RATIOS} value={p.ratio} onChange={p.setRatio} glyph />
      <ParamRow label="生成数量" options={IMG_COUNTS} value={p.genCount} onChange={p.setGenCount} />
    </div>
  )
}

/** 功能条上尚未接通的能力：统一 toast 提示 */
function notReady(what: string) {
  (window as unknown as { flashToast?: (m: string) => void }).flashToast?.(`${what} 即将上线，敬请期待`)
}

/** 在 textarea 光标处插入文本（编辑工具栏用） */
function taInsert(ref: React.RefObject<HTMLTextAreaElement | null>, apply: (v: string, s: number, e: number) => { v: string; c: number }, setText: (t: string) => void) {
  const ta = ref.current
  if (!ta) return
  const res = apply(ta.value, ta.selectionStart ?? 0, ta.selectionEnd ?? 0)
  setText(res.v)
  requestAnimationFrame(() => { ta.focus(); ta.setSelectionRange(res.c, res.c) })
}
function linePrefix(ref: React.RefObject<HTMLTextAreaElement | null>, prefix: string, setText: (t: string) => void) {
  taInsert(ref, (v, s) => {
    const ls = v.lastIndexOf('\n', Math.max(0, s - 1)) + 1
    return { v: v.slice(0, ls) + prefix + v.slice(ls), c: s + prefix.length }
  }, setText)
}
function wrapSel(ref: React.RefObject<HTMLTextAreaElement | null>, a: string, b: string, setText: (t: string) => void) {
  taInsert(ref, (v, s, e) => {
    const sel = v.slice(s, e) || '文本'
    return { v: v.slice(0, s) + a + sel + b + v.slice(e), c: s + a.length + sel.length + b.length }
  }, setText)
}
function insertAt(ref: React.RefObject<HTMLTextAreaElement | null>, snippet: string, setText: (t: string) => void) {
  taInsert(ref, (v, s) => ({ v: v.slice(0, s) + snippet + v.slice(s), c: s + snippet.length }), setText)
}

/** 只替换真实/角色人名 → 男主/女主 */
function replaceNames(text: string): string {
  return text
    .replace(/陈长安/g, '男主')
    .replace(/林清晚/g, '女主')
    .replace(/江鹿伊/g, '女主')
    .replace(/晏沉/g, '男主')
    .replace(/昭王/g, '男主')
}

/** 去掉品牌词和地名 */
function removeBrandsAndPlaces(text: string): string {
  return text
    .replace(/临江市/g, '城市')
    .replace(/VISA/gi, '卡面')
    .replace(/微信二维码/g, '二维码')
    .replace(/微信/g, '消息')
    .replace(/支付宝/g, '支付')
    .replace(/银行卡/g, '卡片')
    .replace(/私人银行编号/g, '编号')
    .replace(/商标|logo/gi, '标识')
    .replace(/二维码/g, '二维码')
}

/** 去掉 @图片N / @图N 引用 */
function removeRefMentions(text: string): string {
  return text
    .replace(/@(?:图|图片)\d+(?:[（(][^）)]*[）)])?/g, '')
    .replace(/[ \t]+/g, ' ')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

/** 简单拆短：按句子保留，最多约 200 字 */
function shortenPrompt(text: string, maxLen = 200): string {
  const compact = text.replace(/\s+/g, ' ').trim()
  if (compact.length <= maxLen) return compact
  const sentences = compact.split(/(?<=[。！？!?；;])/)
  let out = ''
  for (const s of sentences) {
    const next = (out + s).trim()
    if (next.length > maxLen) {
      if (!out) out = s.slice(0, maxLen)
      break
    }
    out = next
  }
  return out.trim() || compact.slice(0, maxLen)
}

/** 提示词输入区：普通可见 textarea + @ 选择图片弹窗（弹窗选项用不同颜色） */
/**
 * 往提示词里追加一个 @令牌。
 * ⚠️ 用户是**打着 @ 打开参考面板**的，所以结尾那个 @ 要吃掉 ——
 * 直接拼接会变成 "@@图片1"（用户 18:46 报的 bug）。
 */
/** 旧接口：没有输入框句柄时的兜底（直接追加到末尾）。优先用 handle 走光标处插入。 */
function appendTokenKeepingAt(prev: string, token: string) {
  const base = /@\s*$/.test(prev) ? prev.replace(/@\s*$/, '') : prev
  // 令牌**后面**也要留一个空格，否则接着打的字会粘在标签上（用户报的
  // 「指定参考图后输入内容和标签一起了」）
  return (base && !/\s$/.test(base) ? `${base} ${token}` : base + token) + ' '
}

/**
 * 节点右下角的缩放手柄：拖动自由改大小（对齐 LibTV 原版）。
 * 为什么要自己写而不用 React Flow 的 NodeResizeControl：它只改节点的顶层
 * width/height，而**落库/重载靠的是 data.width/height**（persistGraph 只序列化 data），
 * 自己写能一次把两份都更新，行为和图片/视频节点的尺寸逻辑一致。
 */
function NodeResizer({ id, w, h, min = 200, onDragStart }: {
  id: string; w: number; h: number; min?: number
  /** 按下瞬间通知外层：文本节点要据此放开编辑态的 16:9 最小高度，否则拖高度没反应 */
  onDragStart?: () => void
}) {
  const rf = useReactFlow()
  /* w0/h0 是**按下那一刻**的尺寸，全程不变 —— 只拿它 + 位移算新尺寸。
     ⚠️ 之前把新尺寸写回 st.w/st.h 再叠加，等于「每帧都在已放大的值上再加一次」，
     轻微拉一下就会指数级放大（用户报的「轻微拉动显示超级无敌大」）。 */
  const [st, setSt] = useState<{
    x: number; y: number; w0: number; h0: number; w: number; h: number
  } | null>(null)

  const onMove = (e: React.PointerEvent) => {
    if (!st) return
    const nw = Math.max(min, Math.round(st.w0 + (e.clientX - st.x) / rf.getZoom()))
    const nh = Math.max(min, Math.round(st.h0 + (e.clientY - st.y) / rf.getZoom()))
    setSt({ ...st, w: nw, h: nh })
    // ⚠️ 两份都要写：卡片是按 `data.width/height` 渲染的
    //（style={{ width: d.width, minHeight }}），只改顶层 width/height 拖动时看不到变化。
    rf.setNodes((nds) => nds.map((n) => (n.id === id
      ? { ...n, width: nw, height: nh, data: { ...n.data, width: nw, height: nh } }
      : n)))
  }
  const onUp = () => {
    if (!st) return
    const nw = st.w
    const nh = st.h
    setSt(null)
    // 两份尺寸都写：顶层给渲染、data 给落库/重载
    rf.setNodes((nds) => nds.map((n) => (n.id === id
      ? { ...n, width: nw, height: nh, data: { ...n.data, width: nw, height: nh } }
      : n)))
    window.dispatchEvent(new CustomEvent('node:update', {
      detail: { id, patch: { width: nw, height: nh,
        meta: { ...((rf.getNode(id)?.data as { meta?: object } | undefined)?.meta ?? {}),
                userSized: true } } },
    }))
  }

  return (
    <span className="node-resizer nodrag nowheel"
          onPointerDown={(e) => {
            if (e.button !== 0) return
            e.stopPropagation()
            e.preventDefault()            // 别让节点跟着一起拖
            onDragStart?.()
            setSt({ x: e.clientX, y: e.clientY, w0: w, h0: h, w, h })
            try { (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId) } catch { /* 忽略 */ }
          }}
          onPointerMove={onMove}
          onPointerUp={onUp}
          onPointerCancel={onUp} />
  )
}

/**
 * 提示词输入框「跟着内容长高」——高度 = 内容高度，框向下延伸。
 *
 * 用户要求：全部节点根据输入提示词的长度调整高度；随后又收紧成
 * 「**大致调整，如果提示词太长只需要略微调整节点长度**」。
 * 所以这里给一个**封顶**：最多长到基础高度的 AG_GROW_MAX 倍，
 * 再长就在框内滚动（这时才滚）。以前 textarea 上写死了 max-height
 * （`.node-composer textarea` 118px / MentionEditor 内联 150px），短提示词也占着位。
 *
 * 配套类：`ag-ta`（解掉 max-height、关掉内部滚动）。value 变化（打字、@ 插入、
 * 粘贴、载入已存提示词）都会重算。先归零再量，才能拿到内容真实高度。
 */
const AG_GROW_MAX = 1.7      // 最多长到基础高度的多少倍（1 = 不长）
const AG_LINE = 24            // 一行约多高（与 MentionEditor 的 minHeight 口径一致）

function useAutoGrow(value: string, ref: React.RefObject<HTMLTextAreaElement | null>, rows = 3) {
  useLayoutEffect(() => {
    const ta = ref.current
    if (!ta) return
    ta.style.height = 'auto'
    const base = rows * AG_LINE + 16
    const cap = Math.round(base * AG_GROW_MAX)
    const want = Math.min(ta.scrollHeight, cap)
    // ⚠️ `scrollHeight` 是「内容 + padding」，**不含边框**；而全局 `* { box-sizing: border-box }`
    // 让 `style.height` **含边框**。两者口径差一个上下边框（本样式各 1px，共 2px），
    // 不补回来的话 clientHeight 会比 scrollHeight 少 2px → 最后 2px 内容被
    // overflowY:hidden 裁掉（实测剧本节点 scrollH=189 / clientH=187 就是这个）。
    const cs = getComputedStyle(ta)
    const chrome = (parseFloat(cs.borderTopWidth) || 0) + (parseFloat(cs.borderBottomWidth) || 0)
    ta.style.height = `${want + chrome}px`
    // 只有真的超出封顶才在框内滚动，平时一律不滚
    ta.style.overflowY = ta.scrollHeight > want + 1 ? 'auto' : 'hidden'
  }, [value, ref, rows])
}

/** 参考图缩略图：按**图片自己的比例**出图（用户要求「略缩图根据参考图的比例调整」）。
    高度固定、宽度按比例算，比例夹在 0.5~2.2 之间免得极端长图撑爆一行。
    /** 参考图缩略图：**统一正方形**（用户要求「调整回正方形」）。
    之前试过按图片自身比例出图（宽图出宽的、竖图出竖的），用户反馈还是方的好看，
    于是回到固定 44×44 —— 直接吃 `.ref-chip-preview` 的 CSS，不用内联尺寸。 */
const REF_CHIP_H = 44

function RefThumb({ fid, alt, title, onClick }:
{ fid: string; alt: string; title?: string; onClick?: () => void }) {
  const img = (
    <img src={fileRaw(fid)} alt={alt} draggable={false}
         className="h-full w-full object-cover" />
  )
  return onClick
    ? <button type="button" className="ref-chip-preview" title={title}
              onClick={(e) => { e.stopPropagation(); onClick() }}>{img}</button>
    : <span className="ref-chip-preview" style={{ cursor: 'default' }}
              title={title}>{img}</span>
}

/**
 * 参考图那一行的拖动排序（图片节点 / 视频节点 / 面板「已引用」共用）。
 * ⚠️ **不要一边拖一边实时换位**：换了位置行会重排、指针底下的目标也跟着变，
 * 来回弹几次最终顺序又回去了。按下时记住所���行的中点，拖动时只算「指针离哪一行最近」，
 * 松手**只提交一次**。
 */
function useRefRowDrag(order: string[], commit: (from: string, to: string) => boolean) {
  const [dragId, setDragId] = useState('')
  /* ⚠️ `axis` 必须有：参考栏是**横向**一排，按 Y 中点比较的话所有胶囊的 mid 都一样，
     落点永远命中第一个 → 拖了等于没拖。按行的实际排列方向取 X/Y。 */
  const st = useRef<{
    fid: string; rows: { fid: string; mid: number }[]; hover: string; axis: 'x' | 'y'
  } | null>(null)
  const commitRef = useRef(commit)
  commitRef.current = commit

  /* ── 长按拖动排序（用户 2026-10-18）─────────────────────────────
     伸手柄去掉之后，排序改成**长按缩略图本身**：
       · 按下后先等 350ms；期间指针移动超过 8px 就取消（那是单击/滚动，不是长按）；
       · 真按住不动的，才进入排序态并捕获指针；
       · 只点一下（<350ms 就抬起）= 普通点击，仍然走「设为主参考图 / 聚焦」。
     ⚠️ 不要改回「pointerdown 立刻排序」：那样每次点缩略图都会先进入拖拽态，
        setPointerCapture 会把 click 吃掉 —— 「点击设为主参考图」就再也点不动。 */
  const holdRef = useRef<{
    fid: string; timer: number; x: number; y: number; el: HTMLElement; pid: number
  } | null>(null)

  const startDrag = (fid: string, el: HTMLElement, x: number, y: number, pid: number) => {
    const host = el.closest('[data-ref-rows]') as HTMLElement | null
    const els = Array.from(host?.querySelectorAll('[data-fid]') || []) as HTMLElement[]
    const rects = els.map((n) => n.getBoundingClientRect())
    // 横向还是纵向：看这一排胶囊在哪个方向铺得更开
    const spreadX = rects.length > 1
      ? Math.max(...rects.map((r) => r.x)) - Math.min(...rects.map((r) => r.x)) : 0
    const spreadY = rects.length > 1
      ? Math.max(...rects.map((r) => r.y)) - Math.min(...rects.map((r) => r.y)) : 0
    const axis: 'x' | 'y' = spreadX >= spreadY ? 'x' : 'y'
    const rows = els.map((n, i) => ({
      fid: n.getAttribute('data-fid') || '',
      mid: axis === 'x' ? rects[i].x + rects[i].width / 2 : rects[i].y + rects[i].height / 2,
    }))
    st.current = { fid, rows, hover: '', axis }
    setDragId(fid)
    // 排序态才捕获指针：滑出原行也能继续收到 move/up
    try { el.setPointerCapture(pid) } catch { /* 忽略 */ }
    // 触发一次 hover 计算，避免原地不动时 hover 为空
    const at = axis === 'x' ? x : y
    let hit = rows[0]
    let best = Infinity
    for (const r of rows) {
      const d = Math.abs(r.mid - at)
      if (d < best) { best = d; hit = r }
    }
    if (st.current) st.current.hover = hit ? hit.fid : ''
  }

  const onRowDown = (fid: string) => (e: React.PointerEvent) => {
    const el = e.currentTarget as HTMLElement
    const pid = e.pointerId
    const sx = e.clientX, sy = e.clientY
    const timer = window.setTimeout(() => {
      holdRef.current = null
      startDrag(fid, el, sx, sy, pid)
    }, 350)
    holdRef.current = { fid, timer, x: sx, y: sy, el, pid }
  }
  const onRowMove = (e: React.PointerEvent) => {
    const h = holdRef.current
    if (h && !st.current) {
      // 还没进入排序态：手指/鼠标移开一点就当作「不是长按」
      if (Math.hypot(e.clientX - h.x, e.clientY - h.y) > 8) {
        window.clearTimeout(h.timer)
        holdRef.current = null
      }
      return
    }
    const cur = st.current
    if (!cur) return
    const at = cur.axis === 'x' ? e.clientX : e.clientY
    let hit = cur.rows[0]
    let best = Infinity
    for (const r of cur.rows) {
      const d = Math.abs(r.mid - at)
      if (d < best) { best = d; hit = r }
    }
    cur.hover = hit ? hit.fid : ''
  }
  const onRowUp = () => {
    const h = holdRef.current
    if (h) { window.clearTimeout(h.timer); holdRef.current = null }
    const cur = st.current
    st.current = null
    setDragId('')
    if (cur && cur.hover && cur.hover !== cur.fid) commitRef.current(cur.fid, cur.hover)
  }
  return { dragId, onRowDown, onRowMove, onRowUp }
}

/**
 * ── 动态端口（用户 2026-10-18 要求，对标 LibTV）──────────────────────
 *
 * 节点左右两侧各有一列端口，列尾跟一个「＋」：
 *   · 端口**默认不渲染**，光标进入节点**外扩 40px** 的感应区才淡入；
 *   · 点「＋」加一个端口，端口纵向排布，加号始终在**最末位**；
 *   · 每个端口自带「×」可删除，删端口时连带清掉挂在它上面的连线。
 *
 * 端口数据存在 `node.data.ports = { in: string[], out: string[] }`，
 * 存的是**端口 id**；React Flow 的 `<Handle id>` 直接用它，
 * 所以连线天然按端口区分，`sourceHandle/targetHandle` 已有链路不用改。
 */

/**
 * 端口「＋」的感应区（用户 2026-10-18：节点向外扩 40px）。
 *
 * ⚠️ 为什么用 JS 而不是 CSS `:hover`：`.react-flow__handle` 靠 absolute + 负
 *    translate 定位，叠 padding 做外扩会把圆整体推偏（实测差 173px）；
 *    改成独立的 probe 元素又会盖住圆本身（实测「鼠标靠近就没了」）。
 *    这里直接量**卡片 rect**、在 JS 里外扩 40px 判定，绕开所有命中测试的坑。
 *
 * 每个节点调一次即可（内部是 window 级监听，按 nodeId 过滤）。
 */
function usePortProximity(nodeId: string) {
  useEffect(() => {
    const node = () => document.querySelector<HTMLElement>(`.react-flow__node[data-id="${nodeId}"]`)
    const onMove = (e: MouseEvent) => {
      const n = node()
      const card = n?.querySelector('.canvas-node, .group-node') as HTMLElement | null
      if (!n || !card) return
      const c = card.getBoundingClientRect()
      const near = e.clientX >= c.left - 40 && e.clientX <= c.right + 40 &&
                   e.clientY >= c.top - 40 && e.clientY <= c.bottom + 40
      if (near) { if (n.dataset.portsNear !== '1') n.dataset.portsNear = '1' }
      else if (n.dataset.portsNear) { delete n.dataset.portsNear }
    }
    const off = () => { const n = node(); if (n?.dataset.portsNear) delete n.dataset.portsNear }
    window.addEventListener('mousemove', onMove, { passive: true })
    window.addEventListener('mouseleave', off)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseleave', off)
    }
  }, [nodeId])
}

/**
 * 节点端口：外观是「圆形 + 中间一个＋号」（对标 LibTV 截图），
 * 功能与原来的默认 Handle **完全一致**（照样能拖线、有磁性吸附）。
 *
 * ⚠️ 关键结构：**Handle 本体 + 一个视觉圆子元素**。
 * React Flow 用 Handle 的位置算连线端点，所以 Handle 必须**留在节点边缘不动**，
 * 圆用子元素 `.port-plus-dot` 通过 `translateX(±26px)` 挪到节点外侧 ——
 * 否则连线会跟着偏 26px、连到圆上而不是节点上（用户 2026-10-18 报过）。
 */
function PortHandle({ nodeId, type }: { nodeId: string; type: 'source' | 'target' }) {
  usePortProximity(nodeId)
  return (
    <Handle
      type={type}
      position={type === 'target' ? Position.Left : Position.Right}
      className="port-plus-handle"
    >
      <span className="port-plus-dot" aria-hidden />
    </Handle>
  )
}

/**
 * 编辑态点画布空白 → 收起节点内的编辑工具条（对齐 LibTV 原版）。
 * 节点内部（含工具条、输入框）点击不算外部。
 */
/**
 * 「点节点外部就关闭」——编辑态 / 放大浮层都靠它收起。
 *
 * ⚠️ **判据不能只认 `.canvas-node` 内部**：放大浮层是 `createPortal` 到
 * `document.body` 的，DOM 上**不在节点里**。只认 `.canvas-node` 的话，
 * 在浮层里点一下输入框就被判成「点外部」→ 立刻关闭 →
 * 症状是「点编辑毫无反应 / 内容没法同步 / 一碰就跳回画布」（用户实测报过）。
 *
 * 所以额外放行三类（**都必须是 portal 到 body 的**，DOM 上不在节点里）：
 *   · `.node-popout` —— 图片/视频节点的提示词放大浮层
 *   · `.fs-panel` / `.fs-mask` —— 文本节点的放大编写弹窗（与 .node-popout 同一个坑）
 *   · `.engine-menu` —— 引擎下拉（同为 portal，且本来就该算「内部」）
 *   · `.edit-ctx-menu` —— 输入框的右键菜单（复制/剪切/粘贴/全选）。
 *     ⚠️ 用户 2026-10-28 反馈：「点击复制粘贴菜单按钮后自动返回取消编辑」。
 *     它也是 portal 到 body 的，不在放行清单里 → 点一下就判「点外部」
 *     → 退出编辑态、编辑框被卸载 → 用户看到「点了没反应还退出了编辑」。
 */
function useCloseEditOnOutside(open: boolean, close: () => void) {
  const closeRef = useRef(close)
  closeRef.current = close
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      const t = e.target as HTMLElement | null
      if (t && t.closest('.canvas-node, .node-popout, .fs-panel, .fs-mask, .engine-menu, .edit-ctx-menu')) return
      closeRef.current()
    }
    window.addEventListener('mousedown', onDown, true)
    return () => window.removeEventListener('mousedown', onDown, true)
  }, [open])
}

/** 文本节点未缩放时的统一卡片高度（用户定的：317 → 调低 → 240 → 最终 210）
 *  ⚠️ 只用于「已经点过『自己编写内容』」的节点（touched / 编辑态）。
 *     没开动过的默认状态用下面的 SQUARE_H（正方形）。 */
const TEXT_H = 210

/** 文本节点**默认状态**的卡片高度：正方形（宽也是 320）。
 *  用户 2026-10-17 口径：默认正方形，点过「自己编写内容」之后才压到 210。 */
/* ⚠️ 空态正方形的高度：必须与 `DEFAULT_SIZE.text.h` **同源**。
   之前这里写死 320，而宽度走 `d.width`（新建节点是 350）→
   新建的文本节点渲染成 350×320，比例 1.094，**不是 1:1**（用户 2026-10-22 报「比例不是1比1」）。
   ✅ 改成引用 DEFAULT_SIZE，以后改基准网格不会再漂。 */
const SQUARE_H = DEFAULT_SIZE.text.h

/** 视频节点的参考角色（用户口径）：@图片N = 指定参考**人物**，另有参考背景 / 参考音频。 */
const REF_ROLES = [
  { key: 'person', label: '人物', token: '图片' },
  { key: 'bg', label: '背景', token: '背景' },
  { key: 'audio', label: '音频', token: '音频' },
] as const
type RefRole = (typeof REF_ROLES)[number]['key']

/** 素材引用的分类（LibTV「素材引用」那一栏） */
const REF_CATS = [
  { key: 'image', label: '图片', Icon: ImageIcon },
  { key: 'video', label: '视频', Icon: Film },
  { key: 'audio', label: '音频', Icon: Music },
  { key: 'text', label: '文本', Icon: FileText },
  { key: 'asset', label: '资产', Icon: FolderOpen },
] as const

export interface RefAssetItem { id: string; name: string; kind: string }
export interface RefTextItem { id: string; name: string }

/**
 * LibTV 风格的「全能参考」面板（1:1 复刻用户给的截图）。
 * 结构：**搜索 → 已引用 → 素材引用（图片 / 视频 / 音频 / 文本 / 资产）**。
 * 两个入口：composer 底栏的「全能参考 ⌄」胶囊、输入框里打 @（由 MentionEditor 触发）。
 *
 * 「已引用」区把我们之前做在缩略图上的能力都保住了：
 * 悬停出放大预览（`.ref-zoom`）、拖动排序（松手提交一次）、× 移除、点一下设为主参考图。
 */
function RefPicker(p: {
  anchor: HTMLElement | null
  onClose: () => void
  refs: string[]
  activeId: string
  /** 点「已引用」的一行 → 把它的令牌（@图片N / @背景N / @音频N）插进提示词 */
  onInsert: (fid: string) => void
  onRemove: (fid: string) => void
  onReorder: (from: string, to: string) => boolean
  onPickAsset: (fid: string) => void
  texts: RefTextItem[]
  onUseText: (nodeId: string) => void
  /** 视频节点：@图片N 是「指定参考人物」，还能标成参考背景 / 参考音频 */
  roleOf?: (fid: string) => string
  onCycleRole?: (fid: string) => void
}) {
  const [q, setQ] = useState('')
  const [cat, setCat] = useState('')
  const [assets, setAssets] = useState<RefAssetItem[]>([])
  const [hover, setHover] = useState('')
  const [drag, setDrag] = useState('')
  const closeRef = useRef(p.onClose)
  closeRef.current = p.onClose
  const popup = useAnchoredPopup(!!p.anchor, p.anchor, {
    minWidth: 302, onOutside: () => closeRef.current(),
  })

  useEffect(() => {
    if (!p.anchor) return
    let stop = false
    fetch('/api/files').then((r) => r.json()).then((res) => {
      if (stop) return
      setAssets((res.files || []).map((f: { id: string; name: string; kind: string }) => ({
        id: f.id, name: f.name, kind: f.kind,
      })))
    }).catch(() => { /* 忽略：面板仍可显示已引用 */ })
    return () => { stop = true }
  }, [p.anchor])

  const kw = q.trim().toLowerCase()
  const hit = (a: { name: string }) => !kw || (a.name || '').toLowerCase().includes(kw)
  // 素材名从刚拉到的素材库里查（面板打开时才需要）
  const nameOf = (fid: string) => assets.find((a) => a.id === fid)?.name || '未命名素材'
  const itemsOf = (key: string) =>
    key === 'text' ? p.texts.filter(hit) : assets.filter((a) => hit(a) && (key === 'asset' || a.kind === key))

  /** 已引用区拖动排序：按下记中点，拖动时只算「指针离哪一行最近」，松手提交一次 */
  const dragRef = useRef<{ fid: string; rows: { fid: string; mid: number }[]; hover: string } | null>(null)
  const onUsedDown = (fid: string) => (e: React.PointerEvent) => {
    const rows = Array.from(popup.ref.current?.querySelectorAll('.refpick-used') || [])
      .map((el) => { const r = el.getBoundingClientRect()
        return { fid: el.getAttribute('data-fid') || '', mid: r.y + r.height / 2 } })
    dragRef.current = { fid, rows, hover: '' }
    setDrag(fid)
    // ⚠️ 指针捕获**只能在这一行自己**（或它的缩略图/名字）上做。
    // 一律捕获会把子元素上的 pointerup/click 全部改派到本行 ——
    // 角色标签与「×」的 onClick 就永远不触发（表现：角色点不动、删不掉）。
    // 判据：事件实际落在本行自己身上才捕获。
    const onRowItself = e.target === e.currentTarget ||
      !!(e.target as HTMLElement).closest('.refpick-thumb, .refpick-name')
    if (!onRowItself) return
    try { (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId) } catch { /* 忽略 */ }
  }
  const onUsedMove = (e: React.PointerEvent) => {
    const st = dragRef.current
    if (!st) return
    let hitRow = st.rows[0]
    let best = Infinity
    for (const r of st.rows) {
      const d = Math.abs(r.mid - e.clientY)
      if (d < best) { best = d; hitRow = r }
    }
    st.hover = hitRow ? hitRow.fid : ''
  }
  const onUsedUp = () => {
    const st = dragRef.current
    dragRef.current = null
    setDrag('')
    if (st && st.hover && st.hover !== st.fid) p.onReorder(st.fid, st.hover)
  }

  return createPortal(
    <div ref={popup.ref} className="refpick nodrag nowheel" data-nodrag style={popup.style}
         onWheel={(e) => e.stopPropagation()}
         onDoubleClick={(e) => e.stopPropagation()}>
      <div className="refpick-search">
        <Search size={13} className="shrink-0" />
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="搜索" />
      </div>

      {p.refs.length > 0 && (
        <>
          <div className="nodrag nowheel refpick-sec">已引用</div>
          {p.refs.map((fid) => (
            <div key={fid} data-fid={fid}
                 className={`refpick-used${drag === fid ? ' dragging' : ''}${p.activeId === fid ? ' active' : ''}`}
                 title={nameOf(fid) + '｜点击插入到提示词，拖动可排序'}
                 onClick={() => p.onInsert(fid)}
                 onMouseEnter={() => setHover(fid)}
                 onMouseLeave={() => setHover('')}
                 onPointerDown={onUsedDown(fid)}
                 onPointerMove={onUsedMove}
                 onPointerUp={onUsedUp}
                 onPointerCancel={onUsedUp}>
              <span className="refpick-thumb"><img src={fileRaw(fid)} alt="" draggable={false} /></span>
              <span className="refpick-name">{nameOf(fid)}</span>
              {/* ⚠️ 行本身有 `onClick={() => p.onInsert(fid)}`（点行 = 插入令牌）。
                  **click 是独立事件，不会被 pointerdown 的 stopPropagation 拦住**
                  —— 它照样从这两个子元素冒泡到行上。
                  症状：点一下角色标签，除了循环角色，还顺手插了个令牌并把面板收起
                  （实测：点一次角色 → 提示词多了 @背景N、面板消失）。
                  所以子元素必须**在 click 阶段也拦一道**。 */}
              {p.roleOf && p.onCycleRole && (
                <span className="refpick-role"
                      title="切换这个参考的角色（决定插到提示词里的令牌）"
                      onPointerDown={(e) => { e.stopPropagation(); p.onCycleRole!(fid) }}
                      onClick={(e) => e.stopPropagation()}>
                  {p.roleOf(fid)}
                </span>
              )}
              {/* onPointerDown：行首 pointerdown 做了 setPointerCapture，
                  click 会被劫持到行身上（用户报的「× 点不动」） */}
              <span className="refpick-x" title="移出参考图"
                    onPointerDown={(e) => { e.stopPropagation(); p.onRemove(fid) }}
                    onClick={(e) => e.stopPropagation()}>×</span>
            </div>
          ))}
        </>
      )}

      <div className="refpick-sec">素材引用</div>
      {REF_CATS.map((c) => {
        const list = itemsOf(c.key)
        const open = cat === c.key
        return (
          <div key={c.key}>
            <button className={`refpick-cat${open ? ' open' : ''}`}
                    onClick={() => setCat(open ? '' : c.key)}>
              <c.Icon size={15} className="shrink-0" />
              <span>{c.label}</span>
              <ChevronRight size={13} className="refpick-arrow" />
            </button>
            {open && (
              <div className="refpick-list">
                {list.length === 0 && <div className="refpick-empty">暂无{c.label}</div>}
                {list.slice(0, 60).map((it) => (
                  <button key={it.id} className="refpick-item"
                          title={it.name}
                          onClick={() => {
                            if (c.key === 'text') p.onUseText(it.id)
                            else p.onPickAsset(it.id)
                            setHover('')
                          }}>
                    {c.key === 'text'
                      ? <span className="refpick-thumb"><FileText size={14} /></span>
                      : <span className="refpick-thumb"><img src={fileRaw(it.id)} alt="" draggable={false} /></span>}
                    <span className="refpick-name">{it.name}</span>
                  </button>
                ))}
                {list.length > 60 && <div className="refpick-empty">还有 {list.length - 60} 项，用搜索缩小范围</div>}
              </div>
            )}
          </div>
        )
      })}

      {hover && (
        <span className="ref-zoom refpick-zoom" style={{ left: 8 }}>
          <img src={fileRaw(hover)} alt="" draggable={false} />
        </span>
      )}
    </div>,
    document.body,
  )
}


/** 摘掉提示词里所有引用标签（用于「从素材面板移除参考图」时同步清理文本）。 */
function stripRefTokens(text: string, n: number): string {
  const re = new RegExp(`@(?:图片|背景|音频)${n}(?![0-9])`, 'g')
  return text.replace(re, '').replace(/[ \t]{2,}/g, ' ').replace(/^\s+|\s+$/g, '')
}

/* ══════════ 原子引用标签（@图片N / @背景N / @音频N）══════════
 * 用户核心要求（20:20）：`@图片N` 是**一个不可拆分的引用标签**，不是普通纯文本。
 * 交互：
 *   · 渲染成高亮色块；点它选中，选中后右上角出现 × 可直接整块删除
 *   · 光标在标签内按**两次 Backspace** 整块删除（500ms 内连续两次，超时自动重置，防误触）
 *   · 删除时通知外部「解绑这张参考图」——只解绑，**不删素材库里的原图**
 *   · 光标不在标签内 → 退化成普通文本删除，两套逻辑互不冲突
 *   · `@图片1 @图片2` 连着写时，删图片2 不会连带删图片1（按区间精确切除）
 * 实现用「高亮层 + 透明文字 textarea」叠一起：textarea 保留原生光标/选区/输入法，
 * 高亮层负责画色块和 ×（pointer-events 只开在 × 上，其余点击穿透给 textarea）。
 */
const REF_TOK_RE = /@(图片|背景|音频)(\d+)/g

interface RefTok { kind: string; n: number; start: number; end: number }

function parseRefToks(text: string): RefTok[] {
  const out: RefTok[] = []
  REF_TOK_RE.lastIndex = 0
  let m: RegExpExecArray | null
  while ((m = REF_TOK_RE.exec(text))) {
    out.push({ kind: m[1], n: +m[2], start: m.index, end: m.index + m[0].length })
  }
  return out
}

/* ══════════ 参考缩略图角标按钮（@ 引用 / 删除）══════════
 * 用户 2026-10-22：「所有节点参考的内容无论是文本还是图片音频脚本这些，
 *   缩略图右下角有一个艾特@ 点击就可以指定这个图片，
 *   右上角有一个删除按钮，删除后和这个连接的节点断开，如果是自己上传的素材直接删除」。
 * · 右下角 @ → 在提示词里插入引用（`@图片N` / `@文本N` …）
 * · 右上角 × → 连线来的 = **断开连线**；自己上传的 = **直接删素材**
 */
function RefChipCornerBtns({ onAt, onDelete, delTitle }: {
  /** 点 @ → 在提示词里指定这个参考（各节点复用已有的 appendPromptRef 之类） */
  onAt?: () => void
  onDelete?: () => void
  delTitle?: string
}) {
  return (
    <>
      {onAt && (
        <button className="ref-chip-at"
                title="在提示词里指定这个参考"
                data-nodrag
                onPointerDown={(e) => e.stopPropagation()}
                onClick={(e) => { e.stopPropagation(); onAt() }}>@</button>
      )}
      {onDelete && (
        <button className="ref-chip-del"
                title={delTitle || '移除这个参考'}
                data-nodrag
                onPointerDown={(e) => e.stopPropagation()}
                onClick={(e) => { e.stopPropagation(); onDelete() }}>×</button>
      )}
    </>
  )
}

export interface RefPromptHandle {
  /** 在光标处插入一个引用令牌（会吃掉光标前那个还没填完的 @） */
  insertToken: (token: string) => void
}

const RefPromptInput = forwardRef<RefPromptHandle, {
  value: string
  onChange: (v: string) => void
  placeholder?: string
  rows?: number
  /** 输入 @ 时回调（打开「全能参考」面板） */
  onMention?: () => void
  /** 把打出来的 @ 删掉时回调（面板应收起 —— 用户报的「删了 @ 菜单还在」） */
  onMentionClose?: () => void
  /** 整块删掉某个引用标签时回调，外部据此解绑参考图 */
  onUnbind?: (t: RefTok) => void
  onKeyDownExtra?: (e: React.KeyboardEvent<HTMLTextAreaElement>) => void
}>(function RefPromptInput({ value, onChange, placeholder, rows = 3, onMention, onMentionClose, onUnbind, onKeyDownExtra }, ref) {
  const taRef = useRef<HTMLTextAreaElement>(null)
  const hlRef = useRef<HTMLDivElement>(null)
  /** 最后一次有效光标位置。点开「全能参考」面板时 textarea 会失焦，
      浏览器把选区塌到末尾 —— 不记住的话，「在光标处插入」会退化成追加到末尾
      （用户报的「插入到中间却跳到最后」）。 */
  const lastCaret = useRef(0)
  /** 待落地的光标位置（插入令牌后，等新 value 生效再设） */
  const pendingCaret = useRef<number | null>(null)
  const [active, setActive] = useState<RefTok | null>(null)
  const [pending, setPending] = useState<number | null>(null)   // 已按下一次 Backspace 的序号
  const timer = useRef(0)
  const toks = useMemo(() => parseRefToks(value), [value])
  const valueRef = useRef(value)
  valueRef.current = value
  useAutoGrow(value, taRef, rows)

  const clearPending = () => { window.clearTimeout(timer.current); setPending(null) }
  useEffect(() => () => window.clearTimeout(timer.current), [])
  /* value 落地后再把光标放到令牌后面 */
  useEffect(() => {
    const p = pendingCaret.current
    if (p === null) return
    const ta = taRef.current
    pendingCaret.current = null
    if (!ta) return
    const at = Math.min(p, value.length)
    ta.focus()
    ta.setSelectionRange(at, at)
  }, [value])
  /* 兜底滚动同步：onScroll 只在用户滚动时触发，自增高/受控重渲染导致的
     scrollTop 变化不会走到那里 —— 结果高亮层停在旧位置，文字和标签错位。
     所以每次渲染后都比一次。 */
  useEffect(() => {
    const ta = taRef.current
    const hl = hlRef.current
    if (ta && hl && Math.abs(hl.scrollTop - ta.scrollTop) > 1) hl.scrollTop = ta.scrollTop
  })

  /** 光标所在的标签：落在区间内、或紧贴标签末尾（按退格正好删它）都算 */
  const tokAt = (pos: number) => toks.find((t) => t.start < pos && pos <= t.end) || null
  const rememberCaret = () => {
    const ta = taRef.current
    if (ta && ta.selectionStart !== null) lastCaret.current = ta.selectionStart
  }
  /** 红色待删除态只在光标还停在这个标签上时保留 */
  const syncActive = () => setActive((prev) => {
    const ta = taRef.current
    const hit = ta ? tokAt(ta.selectionStart) : null
    return prev?.start === hit?.start ? prev : hit
  })

  const removeTok = (t: RefTok) => {
    const cur = valueRef.current
    const left = cur.slice(0, t.start).replace(/[ \t]+$/, '')
    const right = cur.slice(t.end).replace(/^[ \t]+/, '')
    onChange(left + (left && right ? ' ' : '') + right)
    onUnbind?.(t)
    setActive(null)
    pendingCaret.current = left.length
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    onKeyDownExtra?.(e)
    if (e.key !== 'Backspace') { clearPending(); return }
    const ta = taRef.current
    if (!ta) return
    const tok = tokAt(ta.selectionStart)
    if (!tok) { clearPending(); return }      // 不在标签里 → 普通退格
    e.preventDefault()                        // 两次都不让 textarea 动字
    if (pending === tok.n) {
      clearPending()
      removeTok(tok)                          // 第二次：整块删 + 解绑
    } else {
      // 第一次：只标记成「待删除」（红色）。**不要自动复原** ——
      // 用户要求「点一次变红，再点一次直接删」，自动变蓝会让人以为没生效。
      // 红色态在「真的删掉 / 文本变化 / 光标离开该标签」时才清。
      setPending(tok.n)
    }
  }

  const handleChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    const next = e.target.value
    const grew = (next.match(/@/g) || []).length > (value.match(/@/g) || []).length
    const shrunk = (next.match(/@/g) || []).length < (value.match(/@/g) || []).length
    onChange(next)
    if (grew) onMention?.()
    // 把 @ 删掉了 → 面板要跟着收起（之前只处理「打 @ 打开」，忘了「删 @ 关闭」）
    if (shrunk) onMentionClose?.()
    if (e.target.selectionStart !== next.length) clearPending()
    requestAnimationFrame(syncActive)
  }

  useImperativeHandle(ref, () => ({
    insertToken: (token: string) => {
      const ta = taRef.current
      const cur = valueRef.current
      // textarea 可能已失焦（面板是 portal），优先用「记住的光标位置」
      const pos = ta && document.activeElement === ta && ta.selectionStart !== null
        ? ta.selectionStart
        : Math.min(lastCaret.current, cur.length)
      // 光标前那个还没填完的 @ 直接吃掉，避免留下孤零零的 @
      const at = cur.lastIndexOf('@', pos - 1)
      const eat = at >= 0 && pos - at <= 3
      const start = eat ? at : pos
      const left = cur.slice(0, start)
      const right = cur.slice(pos).replace(/^[ \t]+/, '')
      const next = left + (left && !/\s$/.test(left) ? ' ' : '') + token + ' ' + right
      onChange(next)
      // 光标落在令牌后面。⚠️ 必须等 value 真正更新后再设 —— 用 rAF 会在旧文本上算位置，
      // 光标就会落在文本中间（用户报的「输入位置跑到字体中间」）。
      pendingCaret.current =
        start + (left && !/\s$/.test(left) ? 1 : 0) + token.length + 1
    },
  }), [onChange])

  // 高亮层：普通文字透明、标签画成色块
  const layer: React.ReactNode[] = []
  let cur = 0
  toks.forEach((t, i) => {
    if (t.start > cur) layer.push(<span key={'p' + i}>{value.slice(cur, t.start)}</span>)
    const on = active?.start === t.start
    layer.push(
      <span key={'k' + i}
            className={'ref-chip-tok' + (on ? ' active' : '') + (pending === t.n ? ' pending' : '')}>
        {value.slice(t.start, t.end)}
        {on && (
          <span className="ref-chip-x" title="删除这个引用"
                onMouseDown={(e) => { e.preventDefault(); removeTok(t) }}>×</span>
        )}
      </span>)
    cur = t.end
  })
  if (cur < value.length) layer.push(<span key="tail">{value.slice(cur)}</span>)

  return (
    <div className="ref-input">
      <div ref={hlRef} className="ref-input-hl" aria-hidden>{layer}</div>
      <textarea
        ref={taRef}
        value={value}
        rows={rows}
        placeholder={placeholder}
        onChange={handleChange}
        onKeyDown={handleKeyDown}
        onKeyUp={() => { rememberCaret(); syncActive() }}
        onClick={() => { rememberCaret(); syncActive() }}
        onSelect={() => { rememberCaret(); syncActive() }}
        onBlur={() => { rememberCaret(); clearPending() }}
        /* 文本长了 textarea 会内部滚动，高亮层必须同步，否则两层错位 */
        onScroll={(e) => {
          const hl = hlRef.current
          if (hl) hl.scrollTop = e.currentTarget.scrollTop
        }}
        style={{ minHeight: rows * 24 + 16 }}
        className="ref-input-ta ag-ta w-full resize-none rounded-lg border border-[var(--c-border-strong)] outline-none focus:border-[var(--c-accent)]"
      />
    </div>
  )
})

/**
 * 提示词输入框的「放大编辑」浮层。
 *
 * 为什么单独一个组件而不是把 MentionEditor 挪进去：浮层里要能正常打字、
 * 触发 @ 面板、渲染原子引用标签 —— 也就是**同一套输入逻辑**。
 * 所以这里复用 `RefPromptInput`，只是换成一个很大的框。
 *
 * ⚠️ 必须 `createPortal(..., document.body)` + `position: fixed`：
 * 节点在 React Flow 的 transform 容器里，**祖先带 transform 会让 fixed 的
 * 参照系变成那个容器**，坐标直接翻倍、浮层飞到屏幕外（项目已踩过，
 * 同 `RefPicker` / `ModelPickerPanel`）。定位用 JS 按视口算。
 *
 * Esc 关闭；点遮罩关闭；打开时自动聚焦。
 */
function PromptExpandOverlay(p: {
  open: boolean
  onClose: () => void
  value: string
  onChange: (v: string) => void
  placeholder?: string
  onMention?: () => void
  onMentionClose?: () => void
  onUnbind?: (t: RefTok) => void
  handleRef?: React.RefObject<RefPromptHandle | null>
  /** 画布当前缩放：浮层内容跟着一起缩放（与节点内放大跟随缩放的行为一致） */
  scale?: number
  /** 顶部那排胶囊（参考 / 标记 / 特效 / 角色库 / 运镜），由节点传入 */
  topBar?: React.ReactNode
  /** 底部参数栏（模型 / 模式 / 参数 / 发送），由节点传入 */
  bottomBar?: React.ReactNode
}) {
  const taRef = useRef<HTMLTextAreaElement>(null)
  /* ⚠️ **提示直接显示在浮层内部**，不依赖全局 toast。
     原因：放大编辑浮层是 portal 到 body、z-[10000]；而全局 toast 渲染在 Editor 的
     DOM 里（祖先有 stacking context）→ 它的 z-index 只在那个 context 内有效，
     实际层级**低于**浮层 → toast 被整块浮层盖住，点了像"完全没反应"
     （用户 2026-10-22 报「里面的组件功能没有反应」）。 */
  const [hint, setHint] = useState('')
  useEffect(() => {
    if (!p.open) return
    // 等浮层真挂上再聚焦，否则 focus 落在还没渲染的节点上
    const t = setTimeout(() => taRef.current?.focus(), 30)
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') p.onClose() }
    document.addEventListener('keydown', h)
    return () => { clearTimeout(t); document.removeEventListener('keydown', h) }
  }, [p.open, p.onClose])

  if (!p.open) return null
  return createPortal(
    <div
      /* data-prompt-expand：给回归脚本一个稳定锚点。
         ⚠️ 别用 `.z-[10000]` 这类 Tailwind 任意值当选择器 ——
         querySelector 里 `.z-[10000]` 会被当成 CSS 语法直接报错。
         ⚠️ `.node-popout` 这类名是给 `useCloseEditOnOutside` 的放行清单用的：
         本浮层 portal 到 body、不在 .canvas-node 里，不登记会被判成「点外部」而关闭。 */
      data-prompt-expand=""
      className="node-popout fixed inset-0 z-[10000] flex items-center justify-center p-6"
      style={{ background: 'rgba(0,0,0,.55)' }}
      /* 点遮罩关闭，但别让面板内部的点击冒泡上来 */
      onMouseDown={(e) => { if (e.target === e.currentTarget) p.onClose() }}
    >
      {/* ⚠️⚠️ **1:1 复刻 LibTV 的放大编辑**（用户 2026-10-22 给了截图）：
          原来是一个居中的小浮层（max-w-5xl / 白卡片 / 只有标题+输入框+完成），
          LibTV 是**几乎全屏的深色面板**，三段式：
            ① 顶部：参考 / 标记 / 特效 / 角色库 / 运镜 胶囊 + 右上角关闭
            ② 中间：整块深色编辑区（无边框、白字）
            ③ 底部：模型 | 模式 | 参数 | 工具图标 | 积分 | 发送
          ⚠️ 顶部/底部由调用方以 ReactNode 传入（节点各自有模型/模式/参数状态），
             这里只负责"壳" —— 这样视频/图片/文本节点能复用同一套外观。 */}
      <div
        className="nodrag nowheel pe-panel flex h-[92vh] w-full max-w-[min(1180px,96vw)] flex-col overflow-hidden"
        onWheel={(e) => e.stopPropagation()}
        onDoubleClick={(e) => e.stopPropagation()}
        onMouseDown={(e) => e.stopPropagation()}
      >
        {/* ① 顶部：胶囊行 + 关闭（没有标题、没有提示文字 —— 与 LibTV 一致） */}
        <div className="pe-top flex shrink-0 items-center gap-1.5 px-4 pt-4 pb-2">
          {p.topBar}
          {/* 「标记 / 特效 / 角色库 / 运镜」暂未实装 → 在浮层内给出可见反馈 */}
          {(['标记', '特效', '角色库', '运镜'] as const).map((k) => (
            <button key={k} className="cap-pill" title={`${k}（即将上线）`}
                    onClick={(e) => {
                      e.stopPropagation()
                      setHint(`「${k}」即将上线`)
                      window.setTimeout(() => setHint(''), 2200)
                    }}>
              {k}
            </button>
          ))}
          {hint && <span className="pe-hint">{hint}</span>}
          <button className="pe-close ml-auto shrink-0" title="关闭（Esc）"
                  onMouseDown={(e) => e.preventDefault()} onClick={p.onClose}>
            <X size={17} />
          </button>
        </div>
        {/* ② 中间：整块深色编辑区
           ⚠️⚠️ **不再按画布缩放二次缩放**（用户 2026-10-22）：
              「输入的文字一次性显示完，不需要滑动下方滑动条才能显示右侧的文字」
              「放大后输入的文字调整大一些，当前效果很小几乎看不见」
              浮层本身是 `fixed inset-0` 的**全屏**面板，再套一层画布 scale 就是
              二次缩放 → 文字被压到很小、可用宽度被挤窄（于是出现横向/纵向滚动条）。
           ✅ 去掉 scale 后：编辑区宽度 = 面板宽度 → 一行显示完；字号直接用 CSS 的 16px。 */}
        <div className="pe-body min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-4">
          <RefPromptInput
            value={p.value}
            onChange={p.onChange}
            placeholder={p.placeholder}
            rows={16}
            onMention={p.onMention}
            onMentionClose={p.onMentionClose}
            onUnbind={p.onUnbind}
          />
        </div>
        {/* ③ 底部：参数栏（由节点传入） */}
        <div className="pe-foot flex shrink-0 flex-wrap items-center gap-1.5 px-4 pt-2 pb-3">
          {p.bottomBar}
        </div>
      </div>
    </div>,
    document.body,
  )
}

/* ⚠️ **参考图缩略图条**（文本 / 图片节点用）。
   ⚠️ 复用文本节点**编辑态**那套现成样式（`.tn-ref-row` / `.tn-ref-thumb`：
      序号徽标 + 有封面时叠播放三角 + 双击聚焦上游节点）——
      之前只有「编辑态」有这排缩略图，**首次默认状态的 composer 没有**，
      用户看着就像"参考图缩略图丢了"（用户 2026-10-22）。
   ⚠️ items 里 fileId 为空 = 上游节点还没内容 → 用类型图标占位（同编辑态的约定）。 */
function RefThumbStrip({ items }: {
  items: { key: string; fileId?: string; nodeId?: string; type?: 'image' | 'video' }[]
}) {
  if (!items.length) return null
  return (
    <div className="tn-ref-row" data-ref-rows>
      {items.map((it, i) => (
        <button key={it.key} type="button"
                className={`tn-ref-thumb${it.fileId ? '' : ' is-empty'}`}
                title={`参考图 ${i + 1}${it.nodeId ? '｜双击聚焦该节点' : ''}`}
                onDoubleClick={(e) => {
                  e.stopPropagation()
                  if (it.nodeId) {
                    window.dispatchEvent(new CustomEvent('canvas:focus-node', { detail: { id: it.nodeId } }))
                  }
                }}>
          {it.fileId
            ? <img src={fileRaw(it.fileId)} alt="" draggable={false} />
            : <span className="tn-ref-ph">{it.type === 'video'
                ? <Video size={26} strokeWidth={2} /> : <ImageIcon size={24} strokeWidth={2} />}</span>}
          <span className="tn-ref-badge">{i + 1}</span>
          {it.fileId && <span className="tn-ref-play"><Play size={10} fill="currentColor" /></span>}
        </button>
      ))}
    </div>
  )
}

function MentionEditor({ value, onChange, placeholder, rows = 5, mentionOptions = [], onMention, onMentionClose, onUnbindToken, handleRef, onExpandChange, expandSignal, overlayBottom, closeSignal }: {
  value: string
  onChange: (v: string) => void
  placeholder?: string
  rows?: number
  mentionOptions?: { id: string; label: string; thumb?: string; name?: string; color?: string }[]
  /** 输入框里打了 @ → 打开 LibTV 的「全能参考」面板（用户要求） */
  onMention?: () => void
  /** 把 @ 删掉 → 收起面板 */
  onMentionClose?: () => void
  /** 原子引用标签被整块删除 → 外部解绑这张参考图 */
  onUnbindToken?: (t: RefTok) => void
  /** 把输入框句柄交给外层：这样插入令牌能落在**光标处**，而不是一律追加到末尾 */
  handleRef?: React.RefObject<RefPromptHandle | null>
  /** 放大浮层开关变化时通知外层：节点靠它撑住 composer 不被取消选中而卸载 */
  onExpandChange?: (open: boolean) => void
  /** 外部触发「放大编辑」：每次点击 +1（见组件内 useEffect） */
  expandSignal?: number
  /** 放大浮层底部的参数栏（模型/模式/参数/发送），由节点传入 */
  overlayBottom?: React.ReactNode
  /** 外部要求关闭放大浮层：每次点击 +1 */
  closeSignal?: number
}) {
  const innerRef = useRef<RefPromptHandle>(null)
  const promptRef = handleRef || innerRef
  const [mentionOpen, setMentionOpen] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const valueRef = useRef(value)
  valueRef.current = value

  const insertMention = (label: string) => {
    const current = valueRef.current
    const idx = current.lastIndexOf('@')
    if (idx < 0) return
    onChange(current.slice(0, idx) + `@${label}` + current.slice(idx + 1))
    setMentionOpen(false)
  }

  const handleChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    const newVal = e.target.value
    const prevCount = (value.match(/@/g) || []).length
    const newCount = (newVal.match(/@/g) || []).length
    onChange(newVal)
    if (newCount > prevCount) {
      // LibTV 的行为：打 @ 直接弹「全能参考」面板，而不是一个简易下拉
      if (onMention) onMention()
      else if (mentionOptions.length > 0) setMentionOpen(true)
    } else if (!newVal.includes('@')) {
      setMentionOpen(false)
    }
  }

  const rect = textareaRef.current?.getBoundingClientRect()
  useAutoGrow(value, textareaRef, rows)
  /* 右上角「放大」按钮 + 放大浮层。
     ⚠️ `onExpandChange` 把「浮层是否开着」告诉外层节点 —— 节点要靠它
     撑住 composer 不卸载：在浮层里点输入框时 React Flow 会认为你在点画布
     → 节点取消选中 → composer 条件不成立 → 整块连浮层一起消失，
     症状就是「点编辑毫无反应、内容同步不了」。 */
  const [expanded, setExpanded] = useState(false)
  /* ⚠️ **外部（composer 顶部那排的放大按钮）触发放大编辑**：
     父组件每次点击把 `expandSignal` +1，这里监听变化后打开浮层。
     用「计数」而不是布尔，是因为要支持连续点击（布尔第二次点就没变化了）。 */
  useEffect(() => {
    if (expandSignal && expandSignal > 0) setExpanded(true)
  }, [expandSignal])
  /* 外部要求关闭（例如放大浮层里点了发送） */
  useEffect(() => {
    if (closeSignal && closeSignal > 0) setExpanded(false)
  }, [closeSignal])
  useEffect(() => { onExpandChange?.(expanded) }, [expanded, onExpandChange])
  /* 画布缩放：浮层里的内容跟着一起缩 —— 画布放大 200% 时提示词也该变大，
     否则「放大」出来的字反而比节点里还小。订阅 transform 而不是用 rf.getZoom()
     是因为 getZoom 不会触发重渲染，缩放了也更新不到。 */
  const vpZoom = useStore((st) => st.transform?.[2] || 1)

  return (
    <div className="space-y-1.5">
      {/* ⚠️ 放大按钮挂在这一层：`.node-composer` 有 overflow:hidden（为了底部参数行可见），
          绝对定位的按钮必须落在**它里面**并用 `composer-noclip` 之外的容器，
          否则会被裁掉。另外节点里有 transform（React Flow 缩放），
          按钮跟随画布缩放是对的（与 .param-panel 一致）。 */}
      <div className="relative">
        {/* 原子引用输入：@图片N 画成色块、光标在标签内按两次 Backspace 整块删并解绑 */}
        <RefPromptInput
          ref={promptRef}
          value={value}
          onChange={onChange}
          placeholder={placeholder}
          rows={rows}
          onMention={onMention}
          onMentionClose={onMentionClose}
          onUnbind={onUnbindToken}
          onKeyDownExtra={() => setTimeout(() => setMentionOpen(false), 0)}
        />
        {/* ⚠️⚠️ **输入框右上角那个「放大编辑」小按钮已删除**（用户 2026-10-22）：
            功能移到 composer 顶部那排胶囊最右端的放大按钮上，
            由父组件通过 `expandSignal` 递增来触发（见下面的 useEffect）。
            原来那个 absolute 定位的小按钮很难点中（z-index 还被 textarea 压过），删掉更清爽。 */}
      </div>
      <PromptExpandOverlay
        open={expanded}
        onClose={() => setExpanded(false)}
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        onMention={onMention}
        onMentionClose={onMentionClose}
        onUnbind={onUnbindToken}
        scale={vpZoom}
        topBar={<>
          <button className="cap-pill" title="添加参考图（会回到节点上打开面板）"
                  onClick={(e) => {
                    e.stopPropagation()
                    /* ⚠️ 参考面板锚在节点 composer 上，浮层开着时打开会看不见 →
                       先收起浮层（setExpanded 是本组件内的状态），稍后再开面板。 */
                    setExpanded(false)
                    window.setTimeout(() => onMention?.(), 180)
                  }}>
            <Plus size={13} /> 参考
          </button>
        </>}
        bottomBar={overlayBottom || <span className="text-[12px] text-[#8a8a92]">
          {value.length} 字 · Esc 或点外部关闭
        </span>}
      />
      {mentionOpen && mentionOptions.length > 0 && rect && createPortal(
        <div
          data-nodrag
          className="fixed z-[9999] w-72 overflow-hidden rounded-lg border border-[var(--c-border-strong)] bg-[var(--c-surface)] p-1 shadow-2xl"
          style={{ left: rect.left, top: rect.bottom + 4 }}
        >
          <div className="px-2 py-1 text-[10px] uppercase tracking-wider text-[var(--c-fg-4)]">选择要引用的图片</div>
          <div className="max-h-40 overflow-y-auto">
            {mentionOptions.map((opt) => (
              <button
                key={opt.id}
                className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-[var(--c-hover)]"
                onMouseDown={(e) => { e.preventDefault(); insertMention(opt.label) }}
              >
                {opt.thumb && <img src={opt.thumb} alt={opt.label} draggable={false} className="h-8 w-8 rounded border border-[var(--c-border-strong)] object-cover" />}
                <span className="min-w-0">
                  <span className="block text-[12px] font-semibold" style={{ color: opt.color || 'var(--c-fg)' }}>{opt.label}</span>
                  {opt.name && <span className="block truncate text-[10px] text-[var(--c-fg-4)]">{opt.name}</span>}
                </span>
              </button>
            ))}
          </div>
        </div>,
        document.body,
      )}
    </div>
  )
}

function Header(props: { icon: React.ReactNode; label: string; onDelete: () => void; children?: React.ReactNode; className?: string; hidden?: boolean }) {
  return (
    <div className={`node-header ${props.className || ''}`} style={{ display: props.hidden ? 'none' : undefined }}>
      <span className="flex items-center gap-1.5">{props.icon}{props.label}</span>
      <div className="ml-auto flex items-center gap-0.5">
        {props.children}
        <span className="node-toolbar-btn danger" onClick={props.onDelete} title="删除节点">
          <Trash2 size={13} />
        </span>
      </div>
    </div>
  )
}

/** 文本节点：编写内容 / AI 生成分镜提示词 / 图片反推 */
/** 双击这个位置是否应该「聚焦并居中」。
 *
 *  判据（用户 2026-10-25：「文本/音频/脚本节点双击无法居中聚焦」）：
 *   · **`.node-empty` 空态区一律算空白** —— 包括里面那些 `try-item` 按钮。
 *     它们只绑了单击，双击没有任何语义，一律拦住聚焦是错的
 *     （脚本/音频节点中心点正好落在按钮上 → 双击完全没反应，这就是当时的根因）。
 *   · 真正**自己吃双击**的控件才排除：输入框、媒体、标题栏、生成面板、向上弹的菜单。
 */
function canFocusOnDblClick(t: HTMLElement | null): boolean {
  if (!t) return true
  if (t.closest('.node-composer, .node-title, .model-panel, .param-panel,'
    + ' .vid-param, .vid-mode, .vid-mlist, .bt-picker')) return false
  if (t.closest('.node-empty')) return true
  if (t.closest('input, textarea, select, audio, video, img, button,'
    + ' [contenteditable="true"]')) return false
  return true
}

/** 节点标题（可自定义）：**双击标题文字**进入改名，Enter/失焦保存，Esc 取消。
 *
 *  · 有自定义 `title` → 显示它；没有 → 显示传进来的 `fallback`（「文本节点 1」这类默认文案）。
 *  · 保存走与其它字段同一条 `node:update` 通道，刷新后仍在（落 node.data.title）。
 *
 * ⚠️ 只用在**标题双击没有别的语义**的节点上（文本/音频/脚本）。
 *    图片 / 视频节点的标题双击是「打开生成面板」，不能抢 —— 那两个保持原样。
 */
function EditableNodeTitle({ id, title, fallback }:
{ id: string; title?: string; fallback: React.ReactNode }) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)
  const shown = (title || '').trim()

  useEffect(() => {
    if (!editing) return
    const el = inputRef.current
    if (el) { el.focus(); el.select() }
  }, [editing])

  const commit = (v: string) => {
    setEditing(false)
    window.dispatchEvent(new CustomEvent('node:update', {
      // 留空 = 清掉自定义名，回落默认文案
      detail: { id, patch: { title: v.trim() } },
    }))
  }

  if (editing) {
    return (
      <input
        ref={inputRef}
        className="node-title-input nodrag nowheel"
        value={draft}
        placeholder="给它起个名字"
        onChange={(e) => setDraft(e.target.value)}
        onPointerDown={(e) => e.stopPropagation()}
        onDoubleClick={(e) => e.stopPropagation()}
        onBlur={() => commit(draft)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') { e.preventDefault(); commit(draft) }
          else if (e.key === 'Escape') { e.preventDefault(); setEditing(false) }
        }}
      />
    )
  }

  return (
    <span className="node-title-text truncate"
          title="双击自定义标题"
          onDoubleClick={(e) => {
            e.stopPropagation()
            setDraft(shown)
            setEditing(true)
          }}>
      {shown || fallback}
    </span>
  )
}

export function TextNode({ id, data, selected }: NodeProps) {
  const d = data as unknown as WorkbenchNodeData
  const edges = useEdges()
  const nodes = useNodes()
  // 同类型节点里的序号（对齐 LibTV 的「图片节点 1」命名；临时 ghost 节点不计入）
  const typeIdx = nodes.filter((n) => n.type === 'text')
    .findIndex((n) => n.id === id) + 1
  /* ⚠️ 上游连线过来的**图片 / 视频**节点（用户 2026-10-20）。
     要在输入框顶部显示成参考缩略图（带序号徽标 + ▶ 播放图标），
     并在有参考时**隐藏**卡片上那四行「尝试：…」入口。 */
  const upstreamMedia = edges
    .filter((e) => e.target === id)
    .map((e) => nodes.find((n) => n.id === e.source))
    .filter((n): n is NonNullable<typeof n> =>
      !!n && (n.type === 'image' || n.type === 'video'))
    .map((n) => ({ id: n.id, type: n.type as 'image' | 'video',
                   fileId: (n.data as WorkbenchNodeData).fileId }))
  /* 「参考」胶囊上传的图（存 meta.refImages）—— 与图片节点同一套语义。
     ⚠️ Editor 的 `node:update` 是**浅合并**（data 层），
        所以 meta 要自己整个带上，否则会丢掉 meta 里的其它字段。 */
  const manualRefs = ((((d.meta || {}) as Record<string, unknown>).refImages) as string[]) || []
  const refInputRef = useRef<HTMLInputElement>(null)
  const addManualRef = async (f: File) => {
    try {
      const r = await api.upload(f, 'image')
      const next = manualRefs.includes(r.id) ? manualRefs : [...manualRefs, r.id]
      window.dispatchEvent(new CustomEvent('node:update', {
        detail: { id, patch: { meta: { ...(d.meta || {}), refImages: next } } },
      }))
    } catch (e) {
      ;(window as unknown as { flashToast?: (m: string) => void })
        .flashToast?.(`上传参考图失败：${(e as Error).message}`)
    }
  }
  /** 移除一个**自己上传**的参考图（用户 2026-10-22：缩略图右上角的删除按钮）。
   *  ⚠️ 只从参考列表里移除，**不删物理文件** —— 同一个素材可能被别的节点引用着。 */
  const removeManualRef = (fid: string) => {
    const next = manualRefs.filter((f) => f !== fid)
    window.dispatchEvent(new CustomEvent('node:update', {
      detail: { id, patch: { meta: { ...(d.meta || {}), refImages: next } } },
    }))
  }
  const rf = useReactFlow()
  /* 上传 .txt/.md 建出来的节点：直接就是「自己编写内容」那个样子（进来即可写）。 */
  const [editing, setEditing] = useState(() => !!((d.meta || {}) as Record<string, unknown>).fromUpload)
  /* 点画布空白 → **退出编辑**。
     回到哪种视图由「有没有内容」决定（本来就分好的两个分支）：
       · 没内容 → 引导块（提示 + 图标）
       · 有内容 → 大字只读内容视图
     （中途一度做成「只收工具条、编辑面留着」，用户后来明确要「点空白回到引导块」，
       这里改回退出编辑；工具条随之一起收掉。） */
  const [barOn, setBarOn] = useState(true)
  /* ⚠️ `useCloseEditOnOutside` 的关法要**分两种情况**：
       · 放大弹窗开着 → 只关弹窗，**保持编辑态**
         （否则关一次全屏就把编辑态一起带走，用户看到的是「关了就没了」，
          而且 closeEdit 里的 `setText(draft)` 根本来不及跑，内容自然不同步）
       · 弹窗没开 → 才真的退出编辑态 */
  useCloseEditOnOutside(editing, () => {
    if (editMode) { closeEdit(); return }
    setEditing(false); setBarOn(true)
  })
  /* 原版要**连续双击两次**才进编写：第一次双击只是把节点选中，第二次才进。
     ⚠️ 不能直接用 `selected` 判断 —— 双击的第一下 pointerdown 就已经让 React Flow
     选中了节点，等 dblclick 触发时 selected 已经是 true，一次双击就进去了。
     所以要在 **pointerdown 那一刻**记下「按下之前」的状态（那时的 selected 还是上次提交的值）。*/
  const selectedRef = useRef(selected)
  useEffect(() => { selectedRef.current = selected }, [selected])
  /* 一次「双击」的完整事件序列是 down1/up1/down2/up2/dblclick/click/click，
     而 dblclick 是在**第二下之后**才触发的。所以：
       · 只记「第一下」时的选中状态（第二下时节点已经被选中，记了门槛就废了）；
       · pressSeq 要一直撑到 **click** 才清 —— 若在 pointerup 就清，
         第二下又会重新记录，等于没加门槛。*/
  /* 「用户已经开动过这个节点」——点过「自己编写内容」就置位（落库到 meta.touched）。
     置位后即使还没写内容、也点了画布空白收起工具条，空节点也保持**引导态**
     （图5：提示文案 + 图标），不再退回「尝试:」列表（图6）。 */
  const [touched, setTouched] = useState(
    () => !!((d.meta as Record<string, unknown> | undefined)?.touched))
  /**
   * 这个节点的内容是不是 **AI 产出**的（而不是用户写的草稿）。
   *
   * 决定「要不要在下方挂那个继续对话的 composer」—— 用户要求：
   * AI 反推出来的文本节点属于「自己编写内容」的内容，不该再挂那个框。
   *
   * ⚠️ 两个判据缺一不可：
   *   · `meta.fromAI` —— 新节点有（spawnLinkedText 打的标记）；
   *   · 「有正文、但从没 touched 过」—— 补**老节点**的坑：fromAI 是后来才加的，
   *     此前生成的节点一律没有（实测用户画布里那个 337 字的古风仕女节点
   *     meta 全空），只看它 → 老节点会被误判成「引导态」→ composer 又挂出来。
   *   而 touched 一定可靠：用户点「自己编写内容」或进过编辑态都会置位。
   */
  const fromAI = useMemo(() => {
    const m = (d.meta || {}) as Record<string, unknown>
    if (m.fromAI) return true
    const body = (d.content || '').trim()
    return body.length > 0 && !m.touched && !touched
  }, [d.meta, d.content, touched])
  /**
   * 这个节点的内容是不是 **AI 产出**的（而不是用户写的草稿）。
   *
   * 用来决定「要不要在下方挂那个继续对话的 composer」—— 用户要求：
   * AI 反推提示词生成出来的文本节点属于「自己编写内容」的内容，不该再挂那个框。
   *
   * ⚠️ 两个判据缺一不可：
   *   · `meta.fromAI` —— 新生成的节点有（spawnLinkedText 打的标记）；
   *   · 「有正文但从没 touched 过」—— 补**历史节点**的坑：fromAI 是后来才加的，
   *     此前生成的节点一律没有（实测用户画布里那个 337 字的古风仕女节点 meta 全空），
   *     只看 fromAI 就会全部漏掉、改动看起来「没生效」。
   *     而 touched 一定可靠：用户点「自己编写内容」或进过编辑态都会置位。
   */
  const isAiText = useMemo(() => {
    const m = (d.meta || {}) as Record<string, unknown>
    if (m.fromAI) return true
    const body = (d.content || '').trim()
    return body.length > 0 && !m.touched && !touched
  }, [d.meta, d.content, touched])
  /** 用户有没有拖过缩放手柄：拖过就沿用他拖出来的尺寸，没拖过一律 16:9 长方形 */
  const [userSized, setUserSized] = useState(
    () => !!((d.meta as Record<string, unknown> | undefined)?.userSized))
  /** 双击进入编辑时：把画布**聚焦到这个节点（居中）**。
   *  ⚠️ 用户 2026-10-22：「双击节点聚焦后应该居中显示」+ 缩放**保持当前**。
   *  ⚠️⚠️ 坐标必须用**绝对坐标**：`n.position` 对组内子节点是**相对父节点**的，
   *     拿它算中心会偏得离谱（组内节点根本不在视口中间）。
   *  ⚠️ 原来这里是 `zoom: 2`（放大到 200%），按用户要求改成**保持当前缩放**。 */
  const focusNodeAt = () => {
    const n = rf.getNode(id)
    if (!n) return
    const w = n.measured?.width || (d.width as number) || DEFAULT_SIZE.text.w
    const h = n.measured?.height || (d.height as number) || DEFAULT_SIZE.text.h
    const parent = n.parentId ? rf.getNode(n.parentId) : null
    const abs = (n as unknown as { positionAbsolute?: { x: number; y: number } }).positionAbsolute
      || { x: (parent?.position.x || 0) + n.position.x, y: (parent?.position.y || 0) + n.position.y }
    // 用 setCenter（带 zoom）而不是 fitView：fitView 那条路实测没把 zoom 带上去
    /* ⚠️ 缩放分两种（用户 2026-10-22）：
       「双击后聚焦缩放到171」+「有数据缩放到200，没数据就171」
         · 有正文 → 200%；空节点 → 171% */
    const hasContent = !!((d.content as string | undefined) || '').trim()
    rf.setCenter(abs.x + w / 2, abs.y + h / 2, {
      zoom: hasContent ? 2 : 1.71, duration: 320,
    })
  }
  const markTouched = () => {
    if (touched) return
    setTouched(true)
    window.dispatchEvent(new CustomEvent('node:update', {
      detail: { id, patch: { meta: { ...(d.meta || {}), touched: true } } },
    }))
  }
  const pressSeq = useRef(false)
  const rememberSelBeforePress = () => {
    if (pressSeq.current) return
    pressSeq.current = true
    selBeforePress.current = selectedRef.current
  }
  const endPressSeq = () => { pressSeq.current = false }
  /* 正文区不能用 click 重置 pressSeq —— Chromium 在**第一下**之后就会派发 click，
     那样第二下 pointerdown 又会重新记录（此时节点已被选中），门槛等于没有。
     改用「pointerup 后延迟 350ms 再清」，双击的第二下落在窗口内 → 不会重记。*/
  const pressResetTimer = useRef(0)
  const scheduleEndPressSeq = () => {
    window.clearTimeout(pressResetTimer.current)
    pressResetTimer.current = window.setTimeout(() => { pressSeq.current = false }, 350)
  }
  const selBeforePress = useRef(false)
  const [text, setText] = useState(d.content || '')
  // composer / 放大层的输入草稿：不写回节点内容，只有真正进入编辑态才落到 text。
  // （用户要求：输入框内容不实时同步到节点）
  const [draft, setDraft] = useState(d.content || '')
  /** composer / 放大弹窗开着时，节点本体的 composer 要**隐藏**（用户要求：
   *  全屏输入时下面那个输入框不要再露出来 —— 两边内容本来就不互通
   *  （draft ≠ text），同时显示只会让人以为同步坏了）。 */
  const draftTaRef = useRef<HTMLTextAreaElement | null>(null)
  useAutoGrow(draft, draftTaRef, 3)   // 提示词框跟着内容长高、向下延伸
  // 编辑态里「先显示引导、点一下才出输入框」：点引导块置 true 才会渲染 textarea
  const [draftFocus, setDraftFocus] = useState(false)
  const [busy, setBusy] = useState<'' | 'gen' | 'vision'>('')
  const [busyStart, setBusyStart] = useState(0)
  const [err, setErr] = useState('')
  const lastSaved = useRef(text)

  /* 视频生成期间 → 上游连线流光（用户 2026-10-18）。理由同图片节点的同名 effect。 */
  useEffect(() => {
    window.dispatchEvent(new CustomEvent('node:generating', {
      detail: { id, on: busy === 'gen' },
    }))
  }, [busy, id])

  // 停止编辑 400ms 后自动保存（避免每个字符都写库）
  useEffect(() => {
    if (text === lastSaved.current) return
    const t = setTimeout(() => {
      lastSaved.current = text
      window.dispatchEvent(new CustomEvent('node:update', {
        detail: { id, patch: { content: text } },
      }))
    }, 400)
    return () => clearTimeout(t)
  }, [text])

  // 注：编辑态**不因点击空白画布而退出**（LibTV 行为）——
  // 空内容时停在「请编写内容，开始你的创作。」引导块，有内容时停在输入框；
  // 要退出编辑请点工具栏的 ✕ 或按 Esc。

  const busyIcon = busy ? <Loader2 size={13} className="animate-spin text-[var(--c-accent)]" /> : null

  // 识图/对话引擎：doubao（多图一次产出） / deepseek（API 接入） / custom:<id>（外接对话模型）
  // 文本节点只用「对话用途」的外接模型（kind==='chat'），与图片节点的生图模型、视频节点的视频模型互不串台
  // 同样按**使用频率推荐**：聊得最多的那个优先；无历史才回落 doubao
  const [visionEngine, setVisionEngine] = useState<string>(() => {
    const saved = (() => {
      try { return localStorage.getItem('visionEngine') || '' } catch { return '' }
    })()
    if (saved) return saved
    // 设置页「默认模型 → 默认文本模型」（对齐 BeefTV 的 textModel）优先于自动推荐
    const def = useApp.getState().textModel
    if (def) return def
    return recommendModel(['doubao', 'deepseek'], 'doubao')
  })
  // 引擎下拉里的外接对话模型
  const [chatModels, setChatModels] = useState<{ id: string; name: string; model: string }[]>([])
  useEffect(() => {
    api.get('/api/custom-models')
      .then((r: any) => {
        const list = (r.models || []).filter((m: any) => m.kind === 'chat')
        setChatModels(list)
        // 外接对话模型是异步拿到的：初次初始化时它们不在候选里，
        // 这里补一次推荐（若用户还没手动选过引擎）。
        try {
          if (!localStorage.getItem('visionEngine')) {
            const cands = ['doubao', 'deepseek'].concat(list.map((m: any) => `custom:${m.id}`))
            setVisionEngine(recommendModel(cands, 'doubao'))
          }
        } catch { /* ignore */ }
      })
      .catch(() => setChatModels([]))
  }, [])
  const engineLabel = (v: string) => {
    if (v === 'doubao') return '豆包识图'
    if (v === 'deepseek') return 'DeepSeek'
    const m = chatModels.find((x) => `custom:${x.id}` === v)
    if (m) return m.name || m.model
    // 列表还没加载完时，用全局缓存兜底，别退化成「custom:xxxx」
    const cached = customModelLabel(v)
    return cached && cached !== v ? cached : '外接模型'
  }
  const isCustomEngine = (v: string) => v.startsWith('custom:')

  // ── 引擎下拉（两处：节点内 composer + 全屏弹窗）──
  // 用 portal 挂到 body：.node-composer 有 overflow:hidden，向上弹出会被裁掉。
  const [editMode, setEditMode] = useState<'popup' | 'full' | null>(null)
  const [engineMenu, setEngineMenu] = useState(false)
  const [fsEngineMenu, setFsEngineMenu] = useState(false)
  // pill 的 DOM 节点要存在 state 里：portal 首帧渲染时 useAnchoredPopup 拿到的
  // ref.current 还是 null，直接当依赖会导致菜单定位永远算不出来。
  const [engineAnchor, setEngineAnchor] = useState<HTMLButtonElement | null>(null)
  const [fsEngineAnchor, setFsEngineAnchor] = useState<HTMLButtonElement | null>(null)
  const enginePopup = useAnchoredPopup(engineMenu, engineAnchor)
  const fsEnginePopup = useAnchoredPopup(fsEngineMenu, fsEngineAnchor)
  const enginePill = (el: HTMLButtonElement | null) => setEngineAnchor(el)
  const fsEnginePill = (el: HTMLButtonElement | null) => setFsEngineAnchor(el)
  const openEdit = (mode: 'popup' | 'full') => {
    setEngineMenu(false)          // 两种形态的菜单互斥，避免同时展开
    setFsEngineMenu(false)
    /* ⚠️ 同步的关键：从**编辑态**（editing）打开时，放大层必须用 `text`
       而不是 `draft` —— 否则两边是**两个不同的 state**，在放大层里写的字
       永远同步不回编辑框（用户实测报「全屏输入的内容与节点不同步」）。
       反过来（非编辑态、点 composer 的放大）才用 draft：
       那条路径本来就是「输入框内容不实时同步到节点」的既定行为。 */
    if (editing) setDraft(text)
    setEditMode(mode)
  }
  const closeEdit = () => {
    /* 关闭时把草稿落回 `text`（**仅编辑态**）：从编辑态打开的放大层写的是
       draft，关掉时必须回写，否则编辑框里的内容不更新（用户报的第二个问题）。
       非编辑态进来的（composer 的放大按钮）保持只读草稿语义 —— 那是
       「输入框内容不实时同步到节点」的既定行为，不要被改掉。 */
    if (editing) setText(draft)
    setEditMode(null)
    setFsEngineMenu(false)
  }
  /* ⚠️ 取消选中 → 收起引擎菜单（用户 2026-10-25 同一批反馈）。
     菜单是 portal 到 body 上的，**不会随 composer 卸载**；
     outside-click 兜不住所有路径（比如画布 pointerdown 被 stopPropagation 拦掉），
     所以这里按 selected 再保一道，保证「点空白 = 菜单消失、再选中也不复现」。 */
  useEffect(() => {
    if (selected) return
    setEngineMenu(false)
    setFsEngineMenu(false)
  }, [selected])

  // 菜单本体在 body 上（portal），点它自己不算外部点击
  useEffect(() => {
    const h = () => { setEngineMenu(false); setFsEngineMenu(false) }
    window.addEventListener('engine-menu:close', h)
    return () => window.removeEventListener('engine-menu:close', h)
  }, [])
  const taRef = useRef<HTMLTextAreaElement | null>(null)
  const fsRef = useRef<HTMLTextAreaElement | null>(null)

  const switchEngine = (v: string) => {
    setVisionEngine(v)
    // ⚠️ 2026-10-21：选中也算"用过"（原来只有生成成功才记），
    //    否则选了外接对话模型但没生成，下次就不会推荐它。
    markModelUsed(v)
    try { localStorage.setItem('visionEngine', v) } catch { /* 忽略 */ }
  }

  const genPrompt = async () => {
    if (busy) return      // 防重入：避免连点建出多个节点
    // 文生视频分镜提示词：交给 DeepSeek 生成（带上 skill 规范）
    setBusy('gen'); setErr('')
    try {
      // DeepSeek 网页端已移除：固定走 API 接入（Base URL / Key / 模型名在设置页配置）
      const accId = ''
      // ── 收集上游输入：图片节点（识图）+ 文本节点（作为指令） ──
      // 典型用法：把 3 张参考图 + 1 个写有指令的文本节点连到本文本节点，
      // 点「生成」后由模型综合这些输入产出提示词。
      // 直接上游
      const up = edges
        .filter((e) => e.target === id)
        .map((e) => nodes.find((n) => n.id === e.source))
        .filter((n): n is NonNullable<typeof n> => !!n)
      const upTexts = up.filter((n) => n.type === 'text' && (n.data as WorkbenchNodeData).content)
      // 图片：既算「直接连到本节点」的，也算「连在上游文本节点上」的
      // （典型链路：图 → 指令文本 → 本节点，图并不直接连本节点）
      const directImages = up.filter((n) => n.type === 'image' && (n.data as WorkbenchNodeData).fileId)
      const indirectImages = upTexts.flatMap((tn) =>
        edges
          .filter((e) => e.target === tn.id)
          .map((e) => nodes.find((n) => n.id === e.source))
          .filter((n): n is NonNullable<typeof n> => !!n && n.type === 'image' && !!(n.data as WorkbenchNodeData).fileId),
      )
      // 去重（同一张图被直接连和间接连时只算一次）
      const upImages = [...new Map(
        [...directImages, ...indirectImages].map((n) => [n.id, n]),
      ).values()]

      // 有上游图片 → 逐张识图拿到文字描述（单张失败不阻断，只用成功的）
      // 读取上游参考图（转 base64，按所选引擎发送）
      const attachedImages: { name: string; mime: string; b64: string }[] = []
      if (upImages.length > 0) {
        setErr(`正在读取 ${upImages.length} 张参考图…`)
        for (const img of upImages) {
          try {
            const fid = (img.data as WorkbenchNodeData).fileId as string
            const blob = await (await fetch(fileRaw(fid))).blob()
            const b64 = await new Promise<string>((resolve) => {
              const fr = new FileReader()
              fr.onload = () => resolve(String(fr.result || '').split(',')[1] || '')
              fr.readAsDataURL(blob)
            })
            if (b64) attachedImages.push({
              name: `${img.id}.png`, mime: blob.type || 'image/png', b64,
            })
          } catch { /* 单张读取失败不影响其他张 */ }
        }
      }

      // 指令 = 本节点输入框内容 + 上游文本节点内容（后者通常是"请分析并生成…"这类指令）
      const instrParts: string[] = []
      if (text.trim()) instrParts.push(`本节点输入：\n${text.trim()}`)
      for (const t of upTexts) instrParts.push(`上游文本节点：\n${(t.data as WorkbenchNodeData).content}`)
      const instruction = instrParts.join('\n\n') || '帮我构思一个 10 秒的短片'
      setBusy('gen')
      const finalAsk =
        `${instruction}\n\n请输出最终可直接用于文生图工具的提示词本身，不要输出任何解释、分析、表格或多余文字。`
      let genText = ''
      if (isCustomEngine(visionEngine)) {
        // 外接对话模型（设置里自接的 kind==='chat' 模型），图片按 OpenAI 多模态格式随消息发送
        const mid = visionEngine.slice(7)
        const r = await api.post(`/api/custom-models/${mid}/chat`, {
          prompt: finalAsk,
          images: attachedImages,
          timeout: 240,
        })
        if (r && r.ok === false) throw new Error(String(r.error || '外接模型调用失败'))
        genText = String(r?.text || '').trim()
      } else if (attachedImages.length > 0 && (visionEngine === 'doubao' || visionEngine === 'deepseek')) {
        /* ⚠️ 2026-10-21：DeepSeek **网页端识图已删除**，只剩 API；
           而 deepseek-chat 的 API 不吃图片 → 带图时也走**豆包多图识图**，
           否则发给 DeepSeek 必然失败（"图片随消息发送"这句话现在只对自定义多模态模型成立）。 */
        // 豆包：多图 + 指令一次搞定
        const r = await api.post('/api/hub/vision_multi', {
          file_ids: upImages.map((n) => (n.data as WorkbenchNodeData).fileId as string),
          prompt: finalAsk,
        })
        genText = String(r?.text || '').trim()
      } else {
        // DeepSeek API（含豆包不识图时的兜底纯文本路径）
        const canvasId = (window.location.hash.match(/#\/c\/([a-z0-9]+)/) || [])[1] || ''
        const r = await api.post('/api/deepseek/chat', {
          account_id: accId, canvas_id: canvasId, prompt: finalAsk,
          ...(attachedImages.length > 0 ? { images: attachedImages } : {}),
        })
        genText = String(r?.text || '').trim()
      }
      if (!genText) throw new Error('生成没有返回内容，未创建新节点，请稍后重试')
      markModelUsed(visionEngine)   // 成功才计：下次新建优先用同一个引擎
      // 不在当前节点写入，而是自动新建一个文本节点并连线，内容为生成的分镜提示词
      const currentNode = nodes.find((n) => n.id === id)
      // 落点：紧贴本文本节点右侧的空白处，且优先落在用户当前可视范围内
      spawnLinkedText(rf, id, genText)
    } catch (e) { setErr(String((e as Error).message || e)) }
    finally { setBusy('') }
  }

  const reversePrompt = async () => {
    // 反推提示词（已统一到豆包多图识图）：
    // 收集所有相连的图片节点（含指令节点上游的），连同指令一次发给豆包，
    // 不再逐张识别、不再使用固定描述模板 —— 指令以节点内容/上游文本为准。
    if (busy) return
    setBusy('vision'); setErr('')
    try {
      const up = edges
        .filter((e) => e.target === id || e.source === id)
        .map((e) => nodes.find((n) => n.id === (e.target === id ? e.source : e.target)))
        .filter((n): n is NonNullable<typeof n> => !!n)
      const directImgs = up.filter((n) => n.type === 'image' && (n.data as WorkbenchNodeData).fileId)
      const upTexts = up.filter((n) => n.type === 'text' && (n.data as WorkbenchNodeData).content)
      const indirectImgs = upTexts.flatMap((tn) =>
        edges
          .filter((e) => e.target === tn.id)
          .map((e) => nodes.find((n) => n.id === e.source))
          .filter((n): n is NonNullable<typeof n> => !!n && n.type === 'image' && !!(n.data as WorkbenchNodeData).fileId),
      )
      /* 手动上传的参考图也参与反推（meta.refImages 里存的是 fileId） */
      const manualImgs = manualRefs.map((fid) => ({
        id: `manual-${fid}`, data: { ...d, fileId: fid } as WorkbenchNodeData,
      }))
      const imgs = [
        ...new Map([...directImgs, ...indirectImgs].map((n) => [n.id, n])).values(),
        ...manualImgs,
      ]
      if (imgs.length === 0) throw new Error('请先把图片节点连接到本文本节点，或点「参考」上传图片')

      // 指令：本节点内容 > 上游文本节点内容 > 默认反推指令
      const instr = (d.content || '').trim()
        || upTexts.map((t) => (t.data as WorkbenchNodeData).content).join('\n\n').trim()
        || '请分析这几张图片，并生成一个能够指导AI作图工具重新创作类似作品的文生图提示词。提示词需含以下信息：大体内容、场景设定、风格参考、色彩色调、构图视角、附加细节。提示词不需要分级结构，只生成提示词本身。'
      const ask = `${instr}\n\n（共 ${imgs.length} 张参考图，请综合分析后只输出提示词本身。）`

      setErr(`正在用豆包分析 ${imgs.length} 张参考图…`)
      const r = await api.post('/api/hub/vision_multi', {
        file_ids: imgs.map((n) => (n.data as WorkbenchNodeData).fileId as string),
        prompt: ask,
      })
      const t = String(r?.text || '').trim()
      if (!t) throw new Error('豆包没有返回内容，未创建新节点，请稍后重试')
      // 结果节点连到图片源（保持图→文本方向），并自动聚焦
      const firstFrom = directImgs[0]?.id || id
      spawnLinkedText(rf, firstFrom, t)
    } catch (e) { setErr(String((e as Error).message || e)) }
    finally { setBusy('') }
  }

  // 拉线松手时的隐形临时节点：只留 1×1 锚点（必须在所有 hooks 之后早返回），
  // 让连线终点与「＋」按钮精确重合 —— 否则 handle 在节点垂直中点，会断开半截
  if ((d as unknown as { ghost?: boolean }).ghost) {
    return (
      <div style={{ width: 1, height: 1 }}>
        <Handle type="target" position={Position.Left} className="ghost-handle" />
        <Handle type="target" position={Position.Left} className="ghost-handle" />
      </div>
    )
  }

  /* 「已经开动过」= 点过「自己编写内容」/ 进过编辑态 / **已经有正文**。
     ⚠️ 判据不能只看 touched：AI 反推/生成的文本节点内容很长但 `touched` 是空的，
     那样会被当成「默认正方形」显示成 320 高（用户报的「有内容还是那么高」）。
     有正文就按 210 走，内部滚动；只有**空**节点才保持正方形。 */
  const started = touched || editing || !!(d.content as string | undefined)

  return (
    <div className={`canvas-node${editing ? ' node-editing' : ''}`} style={{
      // 宽度固定 320；高度分两种（用户 2026-10-17 明确）：
      //   · **默认状态**（还没点过「自己编写内容」）→ **正方形** 320×320
      //   · **点过「自己编写内容」之后**（touched / 编辑态）→ 高度 210，
      //     内容超出就在内部滚动，卡片不再被长文撑长。
      // 只有用户**拖过缩放手柄**（meta.userSized）才沿用他拖出来的尺寸。
      // ⚠️ 不能只看 data.height —— 老节点可能存着历史遗留的正方形/其它高度，
      // 进出编辑态就会「自动调整比例高度」（用户报的）。
      // ⚠️ 这里必须是 **height** 而不是 min-height：min-height 只是下限，
      //    有内容时卡片照样被撑高（用户报的正是「有数据的还是很长」）。
      width: d.width || DEFAULT_SIZE.text.w,
      /* ⚠️ 带 fileId（挂了音频/视频）时**不要**套高度：
         卡片高度应由媒体自身的比例决定；再强行给高度会在媒体下方顶出一个空盒子。 */
      /* ⚠️ 空态是**正方形** → 高度 = **宽度**（而不是写死的 SQUARE_H）。
         写死会有两种坏结果：
           · 写死 320 → 新节点（宽 350）渲染成 350×320，比例 1.094，**不是 1:1**；
           · 改成 350 → 老节点（data 宽 320）渲染成 320×350，比例 0.914，**同样不是 1:1**。
         ✅ 高度跟着宽度走：320 的老节点 → 320×320；350 的新节点 → 350×350，永远是正方形。 */
      height: userSized ? (d.height || TEXT_H)
        : ((d as WorkbenchNodeData).fileId ? undefined
          : (started ? TEXT_H : (d.width || DEFAULT_SIZE.text.w))),
      // 把节点宽度喂给 CSS：composer 的内边距/字号据此反向补偿
      // （节点越大 → 输入框相对越小；节点越小 → 相对越大）
      ['--nw' as string]: `${d.width || DEFAULT_SIZE.text.w}px`,
    } as React.CSSProperties}
       onDoubleClick={(e) => {
         /* ⚠️⚠️ **非编辑态：双击节点空白处 → 聚焦并居中**
            （用户 2026-10-25：「文本/音频/脚本节点双击无法居中聚焦」；
            图片 / 视频节点本来就有这个行为，这里补齐）。
            ⚠️ 双击**正文**不会走到这里 —— 正文自己的 onDoubleClick 会
               stopPropagation（那是「双击进编辑」，语义不能抢）。
               → 所以：第一次双击（还没选中）= 选中 + 居中；
                 第二次双击（已选中）= 进编辑。 */
         if (!editing) {
           if (!canFocusOnDblClick(e.target as HTMLElement)) return
           e.stopPropagation()
           window.dispatchEvent(new CustomEvent('canvas:focus-node', { detail: { id } }))
           return
         }
         // 编辑态双击 → 出输入框并聚焦。
         // （引导块被第一次点击替换成 textarea 后，双击的第二次事件落在节点根上，
         //   所以这里必须兜住，否则双击引导块反而没反应。）
         e.stopPropagation()
         setDraftFocus(true)
         setTimeout(() => taRef.current?.focus(), 0)
       }}
       onClick={() => {
         // 编辑态下单击**不**再唤出输入框 —— 用户要求只有双击才进编辑/出输入框
         // （否则点一下节点就变成在编辑，看着像"单击就能编辑"）
       }}>
      {/* 默认端口（无 id）：历史连线 sourceHandle/targetHandle 为 null 时挂在它上面，
          删掉会让老节点之间的连线全部断开。动态端口是额外增加的。 */}
      <PortHandle nodeId={id} type="target" />
      {/* 自由缩放**只在「自己编写内容」的编辑态**给（用户要求） */}
      {editing && (
        <NodeResizer id={id} w={(d.width as number) || DEFAULT_SIZE.text.w}
                    h={(d.height as number) || DEFAULT_SIZE.text.h}
                    onDragStart={() => setUserSized(true)} />
      )}
      {/* 标题（文本描述）在功能条下方 */}
      <div className="node-title">
        <FileText size={12} className="shrink-0" />
        <EditableNodeTitle id={id} title={d.title}
                           fallback={<>文本节点 {typeIdx}</>} />
      </div>
      <div className={editing ? 'node-body node-body-editing' : 'node-body'}
           onPointerDown={() => { if (editing && !barOn) setBarOn(true) }}>
        {/* ⚠️ 三分支而不是 `editing && !editMode`：
            ① editing 且**没开放大弹窗** → 正常编辑面（工具条 + 编辑框/引导块）
            ② editing 且**开着放大弹窗** → **什么都不渲染**（用户明确要求：
               「文本节点全屏输入内容后，自己编写内容的编辑框会显示，
               我要的效果是隐藏」）。写 `editing && !editMode ? A : B` 会让
               ②掉进 B 分支、显示「内容视图/引导块」—— 仍然看得见，不符合要求。
            ③ 非编辑态 → 原来那套（有内容看大字 / 没内容看引导）。 */}
        {editing ? (
          editMode ? null : (
          <div className="relative">
            {/* 1:1 对齐 LibTV：编辑时节点上方浮出格式工具栏 */}
            {barOn && (
            <div className="edit-toolbar nodrag nowheel" onDoubleClick={(e) => e.stopPropagation()}>
              {/* 工具条上不再放「✕ 完成编辑」（用户 18:55 要求删掉）：
                  收起编辑态统一走「点画布空白」。 */}
              {(['H1','H2','H3'] as const).map((h, i) => (
                <button key={h} className="et-btn" title={h} onMouseDown={(e) => e.preventDefault()}
                        onClick={(e) => { e.stopPropagation(); linePrefix(taRef, '#'.repeat(i+1) + ' ', setText) }}>{h}</button>
              ))}
              <button className="et-btn" title="引用" onMouseDown={(e) => e.preventDefault()}
                      onClick={(e) => { e.stopPropagation(); linePrefix(taRef, '> ', setText) }}>¶</button>
              <span className="et-sep" />
              <button className="et-btn et-b" title="粗体" onMouseDown={(e) => e.preventDefault()}
                      onClick={(e) => { e.stopPropagation(); wrapSel(taRef, '**','**', setText) }}>B</button>
              <button className="et-btn et-i" title="斜体" onMouseDown={(e) => e.preventDefault()}
                      onClick={(e) => { e.stopPropagation(); wrapSel(taRef, '*','*', setText) }}>I</button>
              <span className="et-sep" />
              <button className="et-btn" title="无序列表" onMouseDown={(e) => e.preventDefault()}
                      onClick={(e) => { e.stopPropagation(); linePrefix(taRef, '- ', setText) }}>≡</button>
              <button className="et-btn" title="有序列表" onMouseDown={(e) => e.preventDefault()}
                      onClick={(e) => { e.stopPropagation(); linePrefix(taRef, '1. ', setText) }}>⒈</button>
              <button className="et-btn" title="分隔线" onMouseDown={(e) => e.preventDefault()}
                      onClick={(e) => { e.stopPropagation(); insertAt(taRef, '---', setText) }}>—</button>
              <span className="et-sep" />
              <button className="et-btn" title="复制全部" onMouseDown={(e) => e.preventDefault()}
                      onClick={(e) => { e.stopPropagation(); try { navigator.clipboard.writeText(text) } catch { /* 忽略 */ } }}>⧉</button>
              <button className="et-btn" title="全屏编辑" onMouseDown={(e) => e.preventDefault()}
                      onClick={(e) => { e.stopPropagation(); openEdit('full') }}>⤢</button>
            </div>
            )}
            {/* 编辑态（LibTV 图3）：内容为空且还没点过引导时显示
                「请编写内容，开始你的创作。」+ 占位图标；点一下（或已有内容）出输入框 */}
            {/* 编辑态里显示**正常的输入框**（占位「输入内容...」）。
                引导块只在「没在编辑」时出现 —— 之前把引导块铺在透明输入框下面，
                结果光标和引导文案叠在一起（用户明确要求改回输入框）。 */}
            {text || draftFocus ? (
              <textarea
                ref={taRef}
                autoFocus value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); setEditing(false) } }}
                className="nodrag nowheel edit-ta"
                placeholder="输入内容..."
              />
            ) : (
              <div className="edit-guide"
                   onClick={() => { setDraftFocus(true); setTimeout(() => taRef.current?.focus(), 0) }}
                   onDoubleClick={(e) => { e.stopPropagation(); setDraftFocus(true); setTimeout(() => taRef.current?.focus(), 0) }}>
                <div className="empty-hint">请编写内容，开始你的创作。</div>
                <div className="mx-auto"><AlignLeft size={56} strokeWidth={2.5} /></div>
              </div>
            )}
          </div>
          )
        ) : text ? (
          /* 有内容：撑满节点剩余高度并可滚动，保证 composer 里输入的内容
             立刻在节点里可见（节点高度固定 210，内容超出则内部滚动）。
             ⚠️ 必须带 `min-h-0`：flex 子项默认 `min-height:auto`，**不会**缩到
             内容以下 —— 少了它，长文会把这块撑到 840px 直接溢出卡片外
             （实测卡片 210、内容 840，滚动条根本不出现）。 */
          <div
            className="nowheel min-h-0 flex-1 overflow-auto whitespace-pre-wrap break-words text-left text-[16px] leading-[1.75] text-[var(--c-fg-2)]"
            title="双击编辑（需先选中节点）"
            onPointerDown={rememberSelBeforePress}
            onPointerUp={scheduleEndPressSeq}
            onPointerCancel={endPressSeq}
            onDoubleClick={(e) => {
              // 「从没开动过 + 本次双击才刚把它选中」→ 先只选中（原版要两次双击）；
              // 已经开动过（touched）或本来就选中 → 一次双击直接进编辑（用户 19:2x 要求）。
              if (!selBeforePress.current && !touched) return
              e.stopPropagation()
              setBarOn(true); setDraft(text); setDraftFocus(true); setEditing(true)
              window.setTimeout(focusNodeAt, 0)
            }}
          >
            {text}
          </div>
        ) : touched ? (
          /* 已经开动过、但还没写内容：只显示引导文案 + 图标（用户要的图5），
             **不再**显示「尝试:」列表；点画布空白收起工具条后也停在这里（不退回图6）。 */
          /* ⚠️ 这里**不能**吞双击（之前 stopPropagation 吞掉了，导致「双击无法编辑」）。
             门槛与「有内容」那条一致；但已经开动过（touched）时一次双击就进。 */
          <div className="node-empty"
               onPointerDown={rememberSelBeforePress}
               onPointerUp={scheduleEndPressSeq}
               onPointerCancel={endPressSeq}
               onDoubleClick={(e) => {
                 if (!selBeforePress.current && !touched) return
                 e.stopPropagation()
                 setBarOn(true); setDraft(text); setDraftFocus(true); setEditing(true)
                 window.setTimeout(focusNodeAt, 0)
               }}>
            <div className="empty-hint">请编写内容，开始你的创作。</div>
            <div className="mx-auto"><AlignLeft size={56} strokeWidth={2.5} /></div>
          </div>
        ) : (
          /* 空态：占位图标 + 「尝试:」动作列表（对齐截图里的空文本节点） */
          <div className="node-empty items-stretch node-empty-scroll nowheel" title="双击编辑">
            {/* 默认态：占位图标 + 生成入口（不含引导文案，
                引导文案「请编写内容，开始你的创作。」只在编辑态出现） */}
            <div className="mx-auto"><AlignLeft size={56} strokeWidth={2.5} /></div>
            {/* ⚠️ 用户 2026-10-20：**连上参考后隐藏这四行「尝试：」入口** ——
                输入框顶部已经显示参考缩略图，卡片再堆四个入口会显得杂乱
                （与 LibTV 截图一致：那里只有一个居中的占位图标）。 */}
            {upstreamMedia.length === 0 && (
            <div className="w-full" onDoubleClick={(e) => e.stopPropagation()}>
              <div className="try-title">尝试:</div>
              {/* 单击直接进编写（用户明确要求改回单次）。
                  「两次双击」那条门槛只留给**双击节点正文**那一条路径。 */}
              <button className="try-item"
                      onClick={(e) => { e.stopPropagation(); markTouched(); setBarOn(true); setDraft(text); setDraftFocus(false); setEditing(true) }}>
                <FileText size={14} className="shrink-0" /> 自己编写内容
              </button>
              <button className="try-item" onClick={(e) => { e.stopPropagation(); genPrompt() }}>
                <Wand2 size={14} className="shrink-0" /> 文生视频
              </button>
              <button className="try-item" onClick={(e) => { e.stopPropagation(); reversePrompt() }}>
                <ScanEye size={14} className="shrink-0" /> 图片反推提示词
              </button>
              <button className="try-item" title="文字生音乐（即将上线）"
                      onClick={(e) => { e.stopPropagation(); (window as unknown as { flashToast?: (m: string) => void }).flashToast?.('文字生音乐即将上线，敬请期待') }}>
                <Music size={14} className="shrink-0" /> 文字生音乐
              </button>
            </div>
            )}
          </div>
        )}
        {err && <div className="mt-2 rounded-md bg-[var(--c-danger-bg)] px-2 py-1 text-[11px] text-[var(--c-danger)]">{err}</div>}
        {busy && (
          <GenProgress
            label={busy === 'gen' ? (visionEngine === 'doubao' ? '豆包正在生成提示词' : 'DeepSeek 正在生成提示词') : '正在反推图片提示词'}
            estimateSec={12}
            startAt={busyStart}
          />
        )}
      </div>

      {/* 下方跟随式 composer（LibTV 形态：大输入框 + 右上放大 + 左模型选择 + 右工具区）
          ⚠️ **只给「引导态」的文本节点** —— 用户明确要求：
            · **引导态**（还没开始写，就是图1 那个「自己编写内容 / 文生视频 /
              图片反推提示词 / 文字生音乐」列表）→ **要显示**，
              选中就能直接打字（用户 22:46「缺少了输入框，补充上」要的就是这个）
            · **自己编写内容的节点**（meta.touched = 用户点过「自己编写内容」
              或进过编辑态）→ **不显示**。正文已经是成品，再挂一个
              「继续对话」的框只会让人分不清哪行字属于正文、哪行是待发送内容。
            · **AI 反推/生成的文本节点**（meta.fromAI）→ **不显示**，
              同上（实测用户画布里那个 337 字古风仕女节点就是这种）

          ⚠️ 判据必须用落库的 `touched`，**不能用 `draft.trim()`**：
            `draft` 的初值就是 `d.content` → AI 生成的节点一选中就有 337 字，
            判据成立 → composer 又挂出来（这个坑踩过一轮）。
          ⚠️ `fromAI` 是后来才给 `spawnLinkedText` 加的标记，**此前生成的节点一律没有**
            （实测用户画布那个 337 字节点 meta 就是 `{}`）。所以它只能**辅助**，
            主判据是 `touched`。 */}
      {selected && !editing && !editMode && !touched && !fromAI && (
        /* ⚠️ 输入框右键 = 编辑菜单（复制/剪切/粘贴/全选），
           **不能**冒泡到画布去弹画布菜单（用户 2026-10-18）。 */
        /* ⚠️ 文本节点的对话框**恢复原来的宽度**（用户 2026-10-22：
           「文本节点首次默认对话框宽度调整回去」）。
           其它节点（图片/视频）保持 -1%（= 对齐 LibTV 实测的 635px），
           这里用 .text-composer 单独把文本节点拉回「比节点宽」的形态
           （老规则：左右各外扩 clamp(110, nw/1.67, 250) → 350 的节点 → 770 宽）。 */
        <div className="node-composer nodrag nowheel relative text-composer"
             onDoubleClick={(e) => e.stopPropagation()}>
          {/* ⚠️⚠️ 上游图片/视频 → 输入框顶部的参考缩略图（用户 2026-10-20）。
               规格按 LibTV 截图：**左上角数字徽标** + 中间 **▶ 播放图标**（视频和图片都带，
               用户明确「图片也带」）；没有生成内容时用类型图标占位。
               双击缩略图 → 聚焦到那个上游节点（与图片节点参考行一致）。 */}
          {/* LibTV 图5：输入区上方一排胶囊 —— +参考 / 标记 / 风格
              （用户 2026-10-20：「文本节点的 AI 对话输入框跟视频/图片节点效果一致」，
               图片/视频节点有这一排，文本节点之前没有 → 补齐） */}
          <div className="mb-2 flex items-center gap-1.5">
            <button className="cap-pill" onClick={(e) => { e.stopPropagation(); refInputRef.current?.click() }}>
              <Plus size={12} /> 参考
            </button>
            <button className="cap-pill" title="标记（即将上线）"
                    onClick={(e) => { e.stopPropagation(); notReady('标记') }}>
              <Tag size={12} /> 标记
            </button>
            <button className="cap-pill" title="风格（即将上线）"
                    onClick={(e) => { e.stopPropagation(); notReady('风格') }}>
              <Palette size={12} /> 风格
            </button>
            {/* 放大编写：放在这一排的最右端（原先是 absolute 钉在右上角） */}
            <button className="composer-expand inline" title="放大编写"
                    onClick={(e) => { e.stopPropagation(); openEdit('popup') }}>
              <Maximize2 size={13} />
            </button>
          </div>
          {/* ⚠️⚠️ **首次默认状态也要显示参考图缩略图**（用户 2026-10-22：
             「所有节点参考图略缩图都丢失了」）。
             ⚠️ 文本节点原本**只有编辑态**有这排缩略图（`.tn-ref-row`，在 draft textarea 上方），
             首次的 composer 没有 → 用户看着就像丢了。
             ⚠️⚠️ 用 `!editing` 与编辑态那份**互斥** —— 实测不加这个条件会
             出现**两个相同缩略图**（编辑态那份 + 这份同时渲染）。 */}
          {!editing && (
            <RefThumbStrip items={[
              ...upstreamMedia.map((m) => ({ key: m.id, fileId: m.fileId, nodeId: m.id, type: m.type })),
              ...manualRefs.map((fid) => ({ key: `manual-${fid}`, fileId: fid })),
            ]} />
          )}
          <input ref={refInputRef} type="file" accept="image/*" hidden
                 onChange={(e) => {
                   const f = e.target.files?.[0]
                   if (f) addManualRef(f)
                   e.target.value = ''
                 }} />
          {/* ⚠️⚠️ 原来这里还有一份**手写的** `.tn-ref-row`（upstreamMedia + manualRefs），
             与上面那个 `<RefThumbStrip>` 数据源完全相同 → **同一块里渲染两遍**，
             实测出现两个一样的缩略图（用户 2026-10-22 报「参考图缩略图丢失」后我自查发现）。
             ✅ 删掉手写那份，统一用 `<RefThumbStrip>`（序号 / 空态图标 / 播放三角 / 双击聚焦 全都有）。 */}
          {false && (
            <div className="tn-ref-row" data-ref-rows>
              {upstreamMedia.map((m, i) => (
                <button key={m.id} type="button"
                        className={`tn-ref-thumb${m.fileId ? '' : ' is-empty'}`}
                        title={`上游${m.type === 'video' ? '视频' : '图片'} ${i + 1}｜双击聚焦该节点`}
                        onDoubleClick={(e) => {
                          e.stopPropagation()
                          window.dispatchEvent(new CustomEvent('canvas:focus-node', { detail: { id: m.id } }))
                        }}>
                  {/* 有数据 → 显示真实封面；没数据 → 用用户指定的空态图形
                      （图片=方形 image 图标 64×63，视频=横向 video 图标 70×45，
                       实测主色都是 #5e5e5e，直接用矢量图标比贴位图更清晰） */}
                  {m.fileId
                    ? <img src={fileRaw(m.fileId)} alt="" draggable={false} />
                    : <span className="tn-ref-ph">{m.type === 'video'
                        ? <Video size={26} strokeWidth={2} /> : <ImageIcon size={24} strokeWidth={2} />}</span>}
                  <span className="tn-ref-badge">{i + 1}</span>
                  {/* ⚠️ ▶ **只在有封面时显示**（用户 2026-10-20）：
                       空态图形本身就是「图片框 / 摄像机」标记，再叠一个播放三角
                       会变成"图标里套图标"，实测很挤、还会在图标上划一道。 */}
                  {m.fileId && (
                    <span className="tn-ref-play"><Play size={10} fill="currentColor" /></span>
                  )}
                  {/* ⚠️ 角标按钮（用户 2026-10-22）：右下角 @ 指定这个参考、
                      右上角 × 断开与上游节点的连线。 */}
                  <RefChipCornerBtns
                    onAt={() => {
                      const token = m.type === 'video' ? `@视频${i + 1}` : `@图片${i + 1}`
                      if (draftTaRef.current) {
                        const ta = draftTaRef.current
                        const pos = ta.selectionStart ?? draft.length
                        const next = draft.slice(0, pos) + (pos && !/\s$/.test(draft.slice(0, pos)) ? ' ' : '') + token + ' ' + draft.slice(pos)
                        setDraft(next)
                        window.setTimeout(() => {
                          ta.focus()
                          const p2 = pos + (pos && !/\s$/.test(draft.slice(0, pos)) ? 1 : 0) + token.length + 1
                          ta.setSelectionRange(p2, p2)
                        }, 0)
                      }
                    }}
                    onDelete={() => {
                      /* 文本节点的 tn-ref-thumb 没有 hover 放大层 → 无需清悬停状态 */
                      const e = rf.getEdges().find((x) => x.source === m.id && x.target === id)
                      if (e) window.dispatchEvent(new CustomEvent(CUT_EDGE_EVENT, { detail: { id: e.id } }))
                    }}
                    delTitle="断开与上游节点的连线" />
                </button>
              ))}
              {/* 手动上传的参考图（接在连线参考后面，序号连续） */}
              {manualRefs.map((fid, i) => (
                <span key={fid} className="tn-ref-thumb"
                      title={`参考图 ${upstreamMedia.length + i + 1}`}>
                  <img src={fileRaw(fid)} alt="" draggable={false} />
                  <span className="tn-ref-badge">{upstreamMedia.length + i + 1}</span>
                  {/* ⚠️ 角标按钮（用户 2026-10-22）：@ 指定 / × 删素材 */}
                  <RefChipCornerBtns
                    onAt={() => {
                      const token = `@图片${upstreamMedia.length + i + 1}`
                      if (draftTaRef.current) {
                        const ta = draftTaRef.current
                        const pos = ta.selectionStart ?? draft.length
                        const next = draft.slice(0, pos) + (pos && !/\s$/.test(draft.slice(0, pos)) ? ' ' : '') + token + ' ' + draft.slice(pos)
                        setDraft(next)
                      }
                    }}
                    onDelete={() => removeManualRef(fid)}
                    delTitle="删除这个素材" />
                </span>
              ))}
            </div>
          )}
          <textarea
            ref={draftTaRef}
            /* ⚠️⚠️ **对齐（用户两次反馈，两次说的是不同东西）**：
               · 2026-10-25 ①「对话框左对齐，要居中」→ 指的是**对话框盒子**自身
                 （已由 `.node-composer.text-composer` 的 `--cw` + `left:50%` 修好，
                  原来 width 与 left/right 同时存在导致 right 被忽略 → 盒子偏左）。
               · 2026-10-25 ②「里面的提示文字现在是居中对齐，应该是左对齐」
                 → 指的是**占位文字**。
               ✅ 拆开处理：**没内容时左对齐**（placeholder 从左上角起，像个正常输入框）；
                  **有内容时保持居中**（这是更早那次明确要求的正文对齐）。
                 这样两个诉求同时成立，也不会出现「输入一半文字跳位」。 */
            /* ⚠️ 用户 2026-11-07：「文本节点对话框输入方式是居中，调整成左对齐」。
               原来按「有没有内容」切换 text-center / text-left，写起来字会跳位置。 */
            className="nodrag nowheel ag-ta text-left"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="写下你想讲的故事、场景或角色设定。例如：一个来自未来的机器人，在城市屋顶看星星。"
            rows={3}
          />
          <div className="composer-foot relative">
            {/* 引擎选择器（1:1 LibTV 模型下拉样式）：点击向下展开 */}
            <button className="engine-pill" ref={enginePill}
                    title="点击切换对话模型"
                    onClick={(e) => { e.stopPropagation(); setFsEngineMenu(false); setEngineMenu(!engineMenu) }}>
              {visionEngine === 'doubao' ? <Sparkles size={13} /> : <Bot size={13} />}
              <span>{engineLabel(visionEngine)}</span>
              <ChevronDown size={12} className="opacity-60" />
            </button>
            <div className="ml-auto flex items-center gap-2">
              <button className="composer-mini" title="翻译（即将上线）"
                      onClick={(e) => { e.stopPropagation(); (window as unknown as { flashToast?: (m: string) => void }).flashToast?.('翻译功能即将上线') }}>
                <Languages size={13} />
              </button>
              <button className="composer-send" title="用所选模型生成"
                      onClick={(e) => { e.stopPropagation(); genPrompt() }}>
                {busy === 'gen' ? busyIcon : '↑'}
              </button>
            </div>
          </div>
        </div>
      )}
      <PortHandle nodeId={id} type="source" />

      {/* 引擎下拉挂到 body（composer 有 overflow:hidden，向上弹出会被裁掉） */}
      {engineMenu && createPortal(
        <div ref={enginePopup.ref} className="engine-menu nodrag nowheel" data-nodrag
             style={enginePopup.style}
             onWheel={(e) => e.stopPropagation()}
             onDoubleClick={(e) => e.stopPropagation()}>
          <EngineMenuBody visionEngine={visionEngine} chatModels={chatModels}
                          onPick={(v) => { switchEngine(v); setEngineMenu(false) }} />
        </div>,
        document.body,
      )}

      {/* 放大编写：居中弹窗（LibTV 图2 —— 半透明遮罩 + 居中大面板，
          内容是 composer 形态：上方输入区、右下参数行、右上角收起） */}
      {editMode && createPortal(
        <div className={`fs-mask ${editMode === 'full' ? 'fs-mask-full' : ''}`}
               onMouseDown={(e) => { if (e.target === e.currentTarget) closeEdit() }}>
          <div className="fs-panel">
            <div className="fs-corner">
              <button className="fs-collapse" title="全屏编辑"
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => openEdit('full')}>⤢</button>
              <button className="fs-collapse" title="收起"
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={closeEdit}>⤡</button>
            </div>
            <textarea
              ref={fsRef}
              autoFocus
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Escape') closeEdit() }}
              className="nodrag nowheel fs-textarea"
              placeholder="写下你想讲的故事、场景或角色设定。例如：一个来自未来的机器人，在城市屋顶看星星。"
            />
            <div className="fs-foot">
              <button className="engine-pill" ref={fsEnginePill} title="点击切换对话模型"
                      onClick={() => { setEngineMenu(false); setFsEngineMenu(!fsEngineMenu) }}>
                {visionEngine === 'doubao' ? <Sparkles size={13} /> : <Bot size={13} />}
                <span>{engineLabel(visionEngine)}</span>
                <ChevronDown size={12} className="opacity-60" />
              </button>
              <div className="ml-auto flex items-center gap-2">
                <span className="composer-mini opacity-70"><Languages size={13} /></span>
                <button className="composer-send" title="生成"
                        onClick={() => { closeEdit(); genPrompt() }}>
                  ↑
                </button>
              </div>
            </div>
          </div>
        </div>,
        document.body,
      )}

      {/* 全屏形态的引擎下拉同样挂 body */}
      {fsEngineMenu && createPortal(
        <div ref={fsEnginePopup.ref} className="engine-menu nodrag nowheel" data-nodrag
             style={fsEnginePopup.style}
             onWheel={(e) => e.stopPropagation()}
             onDoubleClick={(e) => e.stopPropagation()}>
          <EngineMenuBody visionEngine={visionEngine} chatModels={chatModels}
                          onPick={(v) => { switchEngine(v); setFsEngineMenu(false) }} />
        </div>,
        document.body,
      )}
    </div>
  )
}

/** 生成中 / 失败状态角标 */
/* ══════════ 视频「生成失败」卡片（豆包审核拦截）══════════
 * 用户 2026-10-23：
 * ① 失败时**整个卡片**都显示这张失败卡（原来上半部分还留着一个摄像头图标占位，
 *    看着像「没生成出视频的正常空节点」）；
 * ② 「生成失败（账号 acc02）：」这种前缀不要，只显示后面的内容；
 * ③ 显示的必须是**豆包给我们的拒绝原因**，不是我们自己的提示词
 *    （后端 find_rejection_text 已改：只从豆包回复里取）。
 */
export function VidBlockedCard({ reason, taskId, onEditPrompt, className }: {
  reason: string
  taskId?: string
  onEditPrompt?: () => void
  className?: string
}) {
  return (
    <div className={'flex flex-col items-center justify-center gap-1.5 text-center '
                    + (className || '')}>
      {/* ⚠️ **三角形警告**（用户 2026-10-23 确认：「就要三角形警告」）——
         保持 lucide 的 AlertTriangle（红色描边三角），和豆包网页端的失败卡片一致。
         （中途一度换成 AlertCircle 圆形感叹号，被用户否掉了。） */}
      {/* ⚠️ 图标与文字**放大**（用户 2026-10-23：「调整三角形警告样式大一些」） */}
      <AlertTriangle size={34} strokeWidth={1.7} className="text-[#ff4d4f]" />
      <div className="text-[15px] font-medium text-[#ff4d4f]">生成失败</div>
      <div className="text-[12.5px] leading-[1.7] text-[var(--c-fg-3)]">{reason}</div>
      <div className="mt-0.5 flex items-center gap-1.5 text-[10.5px] text-[var(--c-fg-5)]">
        <span>TaskID: {taskId || '-'}</span>
        <button type="button" title="复制 TaskID"
                className="nodrag nowheel rounded p-0.5 transition hover:bg-[var(--c-hover)]"
                onClick={(e) => {
                  e.stopPropagation()
                  void navigator.clipboard?.writeText(String(taskId || ''))
                }}>
          <Copy size={11} />
        </button>
      </div>
      {/* ⚠️ 按钮做得**厚实**一些（用户 2026-10-23：「返回编辑提示词的按钮太细了」）。
          原来 py-1.5 + 11.5px 字 → 只有约 29px 高，看着像一根细线；
          改成 py-2.5 + 13px 半粗字 → 约 40px，跟豆包网页端那张失败卡片一致。 */}
      {onEditPrompt && (
        <button type="button"
                onClick={(e) => { e.stopPropagation(); onEditPrompt() }}
                className="nodrag nowheel mt-2.5 w-full rounded-lg border border-[var(--c-border)]
                           bg-[var(--c-surface)] px-3 py-2.5 text-[13px] font-medium text-[var(--c-fg)]
                           transition hover:bg-[var(--c-hover)]">
          返回编辑提示词
        </button>
      )}
    </div>
  )
}

/** 从错误串里抠出「豆包的拒绝原因」：去掉我们加的所有前缀和尾巴。
 *
 *  ⚠️⚠️ 2026-10-23：**只接受豆包「明确表示失败」的输出**（用户原话：
 *  「生成视频失败卡片只需要接受豆包表示生成失败的输出，不需要豆包返回什么提取什么」）。
 *  豆包正常流程里也会说话（参数确认卡、对声明的回应…），那些**不能**当失败原因。
 *  ✅ 清洗后如果没剩下实质内容 → 回退到**原始 error 里的技术原因**
 *     （如「等待豆包确认生成超时」「上游返回 HTTP 500…」），那才是真正的原因。
 */
export function extractBlockReason(raw: string): string {
  const cleaned = (raw || '')
    /* ⚠️ 前缀可能带**半角**括号/冒号（后端拼的格式不统一），用宽松正则全吃掉 */
    .replace(/^\s*生成失败\s*[（(]\s*账号[^）)]*[)）]\s*[：:]\s*/, '')
    .replace(/^\s*豆包审核未通过[：:]\s*/, '')
    .replace(/已自动声明一次仍未通过，?/, '')
    /* ⚠️ 我们的那句提示在**豆包原文的后面**（不是开头）→ 锚定 ^ 去不掉，
       要用尾部匹配（[\s\S]*$）整段砍掉。 */
    .replace(/请修改提示词或参考图后再试[\s\S]*$/, '')
    .replace(/[（(]可使用提示词框右上角.*$/, '')
    .trim()
  if (cleaned) return cleaned
  /* 没有豆包明确的失败输出 → 退回**技术原因**（去掉我们拼的前缀后），
     而不是拿豆包的正常回复凑数。 */
  const tech = (raw || '')
    .replace(/^\s*生成失败\s*[（(]\s*账号[^）)]*[)）]\s*[：:]\s*/, '')
    .replace(/^\s*豆包审核未通过[：:]\s*/, '')
    .trim()
  return tech || '生成视频可能涉及版权限制，积分将在2小时内退还，请调整描述或素材后重试'
}

/** 失败详情只写控制台（卡面不显示上游 JSON 原文）。
 *
 * ⚠️⚠️ 必须**按任务去重**（用户 2026-10-23 自检发现）：
 *   原来只要 `status === 'failed'` 就打一条 `console.error`，
 *   而画布上每条历史失败的任务在**每次打开画布**时都会重新走这个分支
 *   → 一个有多条失败记录的画布，打开就刷出二十几条 error，
 *   真正的运行时错误全被淹没，控制台不再可用来排查问题。
 * ✅ 同一条任务只打一次（按 taskId 记；没有 id 时用节点+文案兜底）。
 */
const loggedFailures = new Set<string>()
function logFailureOnce(key: string, err: string) {
  if (loggedFailures.has(key)) return
  loggedFailures.add(key)
  /* ⚠️ 用 `console.warn` 而不是 `error`：这是**诊断详情**（失败原因），
     不是运行时异常 —— 界面上已经有失败卡片，控制台不该把历史失败算成 error，
     否则真正的 JS 报错会被淹没、自检也没法用「error 数为 0」当判据。 */
  console.warn('[视频生成失败]', err || '未知错误')
}

function TaskBadge({ nodeId, hideRunning, onNeedsConfirm, onEditPrompt, onBlocked,
                    activeTaskId, onRunStart }: {
  nodeId: string
  /** 「返回编辑提示词」按钮的回调（用户 2026-10-21）：
   *  豆包因版权/人脸拦截失败后，卡片下方给一个按钮回到输入框改提示词。 */
  onEditPrompt?: () => void
  /** 把「豆包在等确认」这个状态告诉父组件。
   *  ⚠️ 参数是**豆包侧的任务 id**（不是本地 task id）——
   *    `open_confirm` 接口要的是 hub 里的那个 id。
   *  ⚠️ 只在**变化时**触发（状态变 or id 变），别每轮轮询都调。 */
  onNeedsConfirm?: (v: boolean, hubTaskId: string, confirmed: boolean) => void
  /** 运行中**不渲染任何东西**（用户 2026-10-17 要求：那句「acc01（Admin，今日余量…）」只留日志）。
   *  ⚠️ 但**「等你确认」不在此列** —— 那个状态必须显示（见下面 needsConfirm 分支）：
   *  此刻豆包根本没在生成，等的是用户去网页回复「确认」，藏起来用户就一直在等。
   *  ⚠️ 注意它只压掉「进行中」那一条：**失败仍然要显示** —— 报错是用户必须知道的，
   *  不能一起藏进日志。轮询也照旧跑，否则发现不了后台任务失败。 */
  hideRunning?: boolean
  /** ⚠️ 豆包审核拦截时，把失败信息**上报给视频节点**——
   *  用户 2026-10-23：失败卡片要占满整个视频卡片（不再留摄像头占位），
   *  而失败状态原本只存在于 TaskBadge 内部 → 需要往上传。 */
  onBlocked?: (info: { kind: string; reason: string; taskId: string } | null) => void
  /** ⚠️ 父组件**当前持有的后端任务 id**（提交成功后才有值）。
   *  轮询据此判断「该不该继续查」：查不到任务时如果父组件说「有任务在跑」，
   *  就**继续轮询**；否则停下来省请求。 */
  activeTaskId?: string
  /** ⚠️ **豆包真的开始生成**了（不是「已提交」，也不是「等你确认」）。
   *  用户 2026-10-23：「前面先显示等待中，等到确定给豆包输入开始生成，再开始生成中」。
   *  → 进度条从这个时刻才开始涨。 */
  onRunStart?: () => void
}) {
  const [openingDoubao, setOpeningDoubao] = useState(false)
  const [state, setState] = useState<{
    status: string; error?: string; progress?: string
    accountLabel?: string; taskId?: string
    /** 豆包在等用户去网页里确认参数（未确认就不会真正开跑） */
    needsConfirm?: boolean
    /** 豆包侧的任务 id（`open_confirm` 接口要用它，不是本地 task id） */
    hubTaskId?: string
    /** 后端解钉时置 true = 用户已在豆包网页确认、任务真正开始生成 */ 
    confirmed?: boolean
    /** ⚠️ 豆包拦截类别（用户 2026-10-21）：'copyright'（版权/侵权）| 'face'（人脸/肖像）。
     *  有值 → 节点里显示豆包那张「生成失败」卡片 + 「返回编辑提示词」按钮。 */
    blockedKind?: string
  } | null>(null)
  /* 把「等确认」状态上报给父组件（父组件要在 GenOverlay 胶囊里放打开按钮）。
     ⚠️ 只在**变化时**上报，别每轮轮询都报 —— 会让父组件白白重渲染。 */
  const lastNC = useRef('')
  useEffect(() => {
    const v = !!state?.needsConfirm
    const hid = state?.hubTaskId || ''
    /* ⚠️⚠️ key 必须**始终带上 hubTaskId**（用户 2026-10-18）：
       原来是 `const key = v ? (hubTaskId || '1') : ''` —— needsConfirm 为 false 时
       key 恒为 ''，于是**豆包受理任务、hubTaskId 到位**这个变化**不会触发上报**，
       父组件的 `vidHubTaskId` 一直是空 → 「打开豆包网页端」按钮迟迟不出现
       （实测豆包确认卡都弹了，按钮还没出来）。
       ✅ 改成 `needsConfirm|hubTaskId`：只要 id 一到位就上报，按钮立刻能点。 */
    const cf = !!state?.confirmed
    const key = `${v ? 1 : 0}|${hid}|${cf ? 1 : 0}`
    if (key !== lastNC.current) { lastNC.current = key; onNeedsConfirm?.(v, hid, cf) }
  }, [state?.needsConfirm, state?.hubTaskId, state?.confirmed, onNeedsConfirm])

  /* ⚠️ **上报豆包拦截信息**（用户 2026-10-23：失败卡片要占满整个视频卡片）。
     只有「有 blockedKind」或「从有变成没有」时才上报，避免每轮轮询都 setState。 */
  const lastBlocked = useRef('')
  useEffect(() => {
    const bk = state?.blockedKind || ''
    const err = state?.error || ''
    const tid = state?.taskId || ''
    const failed = state?.status === 'failed'
    /* ⚠️⚠️ **任何失败态都上报**（用户 2026-10-23：「现在只显示了一个字段 生成失败
       重新编写提示词，将这个改成三角形警告样式的卡片」）。
       不只是 blockedKind（豆包审核拦截），普通失败（提交异常/上游报错）也一样：
       统一都由**视频节点的卡面**渲染那张三角形卡片，这里不再另外渲染任何东西
       → 彻底不会出现「卡面一份 + 下方一份」的重复。 */
    const key = (failed || bk) ? `${bk}|${failed ? 1 : 0}|${tid}|${err.slice(0, 200)}` : ''
    console.log('[DBG onBlocked effect]', JSON.stringify({key, last: lastBlocked.current, st: state?.status, err: (state?.error||'').slice(0,40)}))
    if (key === lastBlocked.current) return
    lastBlocked.current = key
    onBlocked?.((failed || bk)
      ? { kind: bk || 'failed', reason: extractBlockReason(err), taskId: tid }
      : null)
  }, [state?.blockedKind, state?.status, state?.error, state?.taskId, onBlocked])

  useEffect(() => {
    let stop = false
    const tick = async () => {
      /* 本轮结束后还要不要继续轮询（见 finally 里的说明） */
      let keepPolling = true
      try {
        const r = await api.get(`/api/tasks?canvas_id=${(window.location.hash.match(/#\/c\/([a-z0-9]+)/) || [])[1]}`)
        const t = r.tasks.find((x: { source_node_id: string }) => x.source_node_id === nodeId)
        if (!t || stop) {
          if (!stop) {
            setState(t
              ? { status: t.status, error: t.error, progress: t.result?.progress, taskId: t.id,
                  /* ⚠️⚠️ 这条早退路径也要带上 `hubTaskId`（用户 2026-10-18）：
                     任务失败后 `t` 可能查不到（被清理/换了任务），
                     但 `provider_task_id` 还在 —— 没有它，
                     失败提示里的「打开豆包网页确认」按钮就点不动。 */
                  hubTaskId: t.provider_task_id || '' }
              : null)
          }
          /* ⚠️ 查不到任务：父组件说「有任务在跑」→ 继续轮询；
             父子都不知道 → 停下来省请求（否则每个节点都在空转）。 */
          keepPolling = !!(activeTaskId)
          return
        }
        let accountLabel = ''
        let accountId = t.result?.account_id || ''
        /* ⚠️ 一次请求同时取两样东西，别拆成两个 if：
           ① 兜底 account_id（result 里还没写入时）
           ② 豆包「等你确认参数」的状态 —— 带参考图提交时豆包不会直接开跑，
              而是先回一条参数确认卡，**必须有人在豆包网页里回复「确认」**。
              不透传的话节点上只有「生成中 XX%」，用户会一直等、
              等几十分钟才发现根本没开始（用户实测报过「一直生成中但没制作出来」）。
              后端已用 `_pinned_msg` 把这条 message 钉住（心跳不会覆盖它）。
           ⚠️ 之前这段挂在 `if (!accountId && ...)` 下面 ——
              而 accountId 在正常情况下**本来就有值**，等于永远走不到（白写）。 */
        let needsConfirm = false
        let hubMsg = ''
        let hubTaskId = ''
        let confirmed = false
        let blockedKind = ''
        if (t.provider_task_id) {
          try {
            /* ⚠️ 按 id **精确查**这一个任务，别拉整个列表再 find：
               `/api/hub/tasks` 默认只返回最近 30 条，画布上任务一多，
               正在等确认的那个会被挤出列表 → 按钮不出现（用户报过）。
               ✅ 后端提供了 `/api/hub/task/{id}` 精确查询。 */
            const h = await api.get(`/api/hub/task/${t.provider_task_id}`)
            const ht = h?.ok ? h.task : null
            if (ht?.account_id && !accountId) accountId = ht.account_id
            /* ⚠️⚠️ `hubTaskId` 必须**无条件**取（用户 2026-10-18）：
               原来只在「message 匹配到等你确认」那一支里赋值 →
               豆包刚受理、还没回确认状态时它一直是空 →
               「打开豆包网页端」按钮不出现（用户要"生成中 N% 后面就跟一个按钮"）。
               ✅ 现在只要 hub 任务查得到就把 id 带上；按钮的显示在父组件里判。 */
            hubTaskId = (ht?.id as string) || t.provider_task_id || ''
            /* ⚠️ `confirmed` 由**后端**在解钉时置 true（用户 2026-10-18）：
               这是「用户已在豆包网页确认、任务真正开始生成」的**权威信号**。
               之前在前端靠「needsConfirm 变 false」推断 —— 任务刚提交时它本来就是 false，
               会把按钮**先显示又隐藏**，正好和用户要求相反。 */
            confirmed = !!(ht?.confirmed as boolean)
            if (ht?.message && /等你确认|要求确认|手动输入/.test(ht.message)) {
              needsConfirm = true
              hubMsg = ht.message as string
            }
            /* ⚠️⚠️ **「豆包真的开始生成」的判定**（用户 2026-10-23：
               「前面先显示等待中，等到确定给豆包输入开始生成，再开始生成中」）。
               ⚠️⚠️ 判据必须**只认权威信号** —— 之前写成「消息非空且不是确认卡」，
                  结果**太早触发**：豆包刚受理时消息是「排队中，等待可用账号…」，
                  它不是确认卡 → 进度立刻开始涨 → 紧接着豆包才回确认卡
                  → 出现「等你确认 21%」这种自相矛盾的画面（实测）。
               ✅ 现在只认这三种权威信号：
                  ① `confirmed` —— 后端解钉（用户已在豆包网页回复「确认」）；
                  ② message 含「已确认，开始生成」；
                  ③ message 含「豆包生成中」——生成中心跳（hub 的 _progress_text）。
               「排队中…」「⏸ 等你确认…」都**不算**开始。 */
            const hubMsgNow = (ht?.message as string) || ''
            const reallyGenerating = confirmed
              || hubMsgNow.includes('已确认，开始生成')
              || hubMsgNow.includes('豆包生成中')
            if (ht && reallyGenerating && !needsConfirm) {
              onRunStart?.()
            }
            /* ⚠️ 用户 2026-10-21：豆包因版权/人脸拦截时，hub 任务上带 blocked_kind
             *   → 节点里复刻豆包那张「生成失败」卡片。
             * ⚠️⚠️ 2026-10-23：**hub 查不到时要兜底**。
             *   blocked_kind 原本只在 hub 的**内存任务**对象上（/api/hub/task/{id}），
             *   而 hub 任务会随服务重启丢失 → 查不到 → 这整段被 catch 跳过 →
             *   前端拿不到 blockedKind → 「整卡失败卡片」不触发，
             *   反而走普通 failed 分支（胶囊浮层）→ 和卡面显示重复。
             *   ✅ 兜底读 /api/tasks 返回的**顶层** blocked_kind
             *   （后端 _task_from_row 已把它从 params 提到顶层）。 */
            if (ht?.blocked_kind) blockedKind = String(ht.blocked_kind)
          } catch { /* ignore */ }
        }
        /* ⚠️⚠️ 兜底：**hub 查不到、或者没有 provider_task_id** 时，
           从 /api/tasks 返回的**顶层** blocked_kind 取
           （后端 _task_from_row 已把它从 params 提到顶层）。
           ⚠️ 必须放在 `if (t.provider_task_id)` 块**外面** ——
           放里面的话，没有 provider_task_id 的任务会整段跳过 → 又拿不到。 */
        if (!blockedKind) {
          const bkTop = (t as unknown as { blocked_kind?: string })?.blocked_kind
          if (bkTop) blockedKind = String(bkTop)
        }
        if (accountId) {
          try {
            const s = await api.get('/api/hub/state')
            const acc = (s.accounts || []).find((a: { id: string }) => a.id === accountId)
            /* ⚠️ 用户 2026-11-07：「所有节点关于剩余额度的东西删除掉」→ 只留账号名，不再显示余量 */
            if (acc) accountLabel = acc.nickname ? `${acc.id}（${acc.nickname}）` : acc.id
            else accountLabel = accountId
          } catch { accountLabel = accountId }
        }
        if (!stop) setState({
          status: t.status, error: t.error,
          // 等确认时用 hub 的那句原文（写清了要做什么），否则用后端 progress
          progress: needsConfirm ? hubMsg : t.result?.progress,
          accountLabel, taskId: t.id, needsConfirm, hubTaskId, confirmed,
          blockedKind,
        })
      } catch { /* ignore */ } finally {
        /* ⚠️⚠️ **排下一轮必须放在 finally 里**（用户 2026-10-23：
           「现在全部账号都在风控中，没有任何提醒」—— 根因就在这里）。
           原来这行写在 try 之后，而 try 里有 `return`
           （「当前还没查到任务」那条早退路径）→ **直接跳过了排下一轮的语句**
           → **轮询永久停止**。
           后果链：节点刚挂载时还没有任务 → 轮询停了 → 用户点生成、任务建好了
           → 它再也不去看 → `state` 永远是 null → onBlocked 不触发
           → **失败卡片不出现** → 用户完全看不到失败原因（只有选中时才可见的
           composer 红条，取消选中就没了）。
           ✅ 放进 finally：任何 return / 异常都会继续排下一轮。 */
        /* 轮询间隔 1.5s（原来 3s）：等确认时「打开豆包网页端」按钮要**尽快**出现
           —— 用户在豆包网页上已经看到确认卡了，画布上却半天才冒出按钮，很别扭。
           1.5s × 若干节点 = 请求量可接受（都是本地后端）。 */
        if (keepPolling && !stop) setTimeout(tick, 1500)
      }
    }
    tick()
    return () => { stop = true }
  }, [nodeId, activeTaskId])
  // ⚠️ `cancelled` 必须和 `done` 一起在这里返回 null —— 以前只判 done/failed，
  // 取消后的任务两个分支都不匹配 → 继续渲染「进行中」那一套 →
  // **进度条一直转、提示条一直挂着**，用户点了取消却像没生效（实测等了 240s+）。
  /* ⚠️ 2026-10-21 用户要求：删除「打开豆包网页端 / 网页确认」这套入口。
     失败时不再引导去网页，只给原因（版权/人脸还有专门的失败卡片）。 */

  if (!state || state.status === 'done' || state.status === 'cancelled') return null
  if (state.status === 'failed') {
    /* ⚠️⚠️ **失败一律由视频节点的卡面渲染那张三角形卡片**
       （用户 2026-10-23：改成三角形警告样式的卡片）。
       这里**不再**渲染胶囊浮层 / 红色文字条 → 不会出现两处重复。 */
    logFailureOnce(state.taskId || `${nodeId}:${state.error || ''}`, state.error || '')
    return null
    /* eslint-disable-next-line no-unreachable */
    const friendly = /审核|没有视频数据|提示词|模型拒绝|内容/.test(state.error || '')
    /* ⚠️⚠️ 「等待豆包确认生成超时」这类失败，要给一个**能点开豆包网页**的按钮
       （用户 2026-10-18）。
       原因：直接点错误里的 URL 链接 → 用**用户自己的浏览器**打开，
       而那个浏览器多半**没登录豆包** → 跳到登录页、根本看不到那个会话。
       ✅ 改成按钮 → 走后端 `open_confirm` 接口 → 用**生成该视频那个账号的 cookies**
          启动一个独立浏览器窗口 → 打开即是已登录的会话页。
       ⚠️ 认这类失败的判据：文案里同时有「确认」和 doubao.com 的会话链接。 */
    /* ⚠️⚠️ 用户 2026-10-21：**复刻豆包那张「生成失败」卡片**。
       只在豆包因**版权 / 人脸**拦截时出现（hub 任务带 blocked_kind）；
       其它失败仍用下面那条红色文字条。
       卡片形态照豆包网页端：红色描边三角 + 红色「生成失败」+ 灰色原因 + TaskID（可复制）
       + 下方新增「返回编辑提示词」按钮。 */
    if (state.blockedKind) {
      /* ⚠️ 失败卡片现在**由视频节点的媒体区直接渲染**（占满整个卡片，
         不再是「上面摄像头 + 下面一条失败条」两段拼的，用户 2026-10-23）。
         这里返回 null，避免重复渲染一张。 */
      return null
    }
    /* ⚠️⚠️ **失败态直接复用 GenOverlay**（用户 2026-10-22：「失败，就显示生成失败四个字
       + 重新编写提示词按钮，**跟进行中的样式一致**」）。
       · 遮罩 + 胶囊与「生成中」**完全相同**，只是不转圈、没有百分比；
       · **不再显示** state.error 原文（上游 JSON 会把节点撑满），详情写控制台；
       · 正在生成 → 走上面的进度浮层（不变）。 */
    logFailureOnce(state.taskId || `${nodeId}:${state.error || ''}`, state.error || '')
    return (
      <GenOverlay pct={0} stage="生成失败" startAt={0}
                  onEditPrompt={onEditPrompt || (() => {})} />
    )
  }
  const progressText = state.progress || '任务已提交，等待生成…'
  const bare = progressText.replace(/^豆包/, '').replace(/^[·\s]+/, '')
  /* ⚠️⚠️ 顺序至关重要：**「等你确认」要排在 `hideRunning` 之前**判断。
     `hideRunning` 是用户 2026-10-17 定的「运行中不显示任何提示」，
     而「等你确认」恰恰**不能**藏 —— 那一刻豆包根本没在生成，
     等的是用户去网页里回复「确认」。藏起来就退回到老问题：
     节点上只有「生成中 XX%」，用户等几十分钟才发现压根没开始。
     判据：这个状态**需要用户动手**，不属于「还在跑」。 */
  /* ⚠️⚠️ 「等你确认」**不在这里渲染**，只把状态上报给父组件。
     原因（用户 2026-10-18）：入口要放在**「生成中 XX%」那个胶囊里**
     （就是原来「取消」按钮的位置），不是另起一条橙色横幅。
     而且横幅是 `border-t` 的整行块，会把节点撑高、跟下面的内容挤开。
     ✅ 父组件（视频节点）拿到 needsConfirm 后，在 GenOverlay 胶囊里放
        「打开豆包网页端」按钮。
     ⚠️ 这里的 return null 是**有意的**：等确认时不要在节点底部再画一条。 */
  if (state.needsConfirm) return null
  // 运行中：用户要求节点上不显示任何提示
  if (hideRunning) return null
  /* ⚠️ 拼接方式原来有两个问题（实测文案变成
   *   「豆包（acc01（Admin，今日余量 2 次))生成中，已等待 150 秒…」，括号套了三层、
   *   而且「))生成中」中间没空格）：
   *   ① accountLabel 本身已含「acc01（Admin，…）」，再套一层「豆包（…）」就是多余括号
   *      → 改成「· 」分隔，只留一层；
   *   ② progressText 可能以「豆包」开头（hub 的文案习惯），`replace(/^豆包/,'')` 剥掉
   *      之后**没补分隔符** → 改成剥完再加「· 」。
   * 顺带把「豆包」这两个字去掉 —— 任务条本来就挂在豆包节点上，不必重复。 */
  const displayText = state.accountLabel
    ? `${state.accountLabel} · ${bare}`
    : bare
  return (
    /* ⚠️ `nodrag nowheel` 必需：项目里所有可交互浮层都要加这一对，
       否则节点的拖拽逻辑会抢走 pointerup → 不触发 onClick。 */
    <div className="nodrag nowheel flex items-center gap-1.5 border-t border-[var(--c-border)] px-3 py-2 text-[11px] text-[var(--c-accent-text)]">
      <Loader2 size={12} className="animate-spin" />
      <span className="min-w-0 flex-1 truncate" title={displayText}>{displayText}</span>
      {/* ⚠️ **取消按钮已移除**（用户 2026-10-18）。
         之前这个按钮**取消不掉真正的任务**：
           · 后端 `/api/generate/tasks/{id}/cancel` 只是把本地任务标记成 cancelled，
             豆包侧的生成**照旧继续**，视频出完后账号余量照扣；
           · 界面上的进度条会消失 → 用户以为任务停了，其实它还在烧额度；
           · 更糟的是用户会反复「取消 → 看不到结果 → 再提交一次」，
             一次想要的结果变成两次计费。
         这属于「按钮说能取消、实际不能」的误导性 UI，比没有更糟，故移除。
         ⚠️ 想真正止损只能去豆包网页端操作 —— 见下方「等你确认」提示。 */}
    </div>
  )
}


/* ── 节点创建动画：1:1 → 16:9（用户 2026-10-21）────────────────────────
 *  · 时机：**节点刚创建**时立即播一次；已经定过比例的老节点 / 刷新重载都不播。
 *  · 几何：**左上角固定、高度不变**，宽度从 1:1 的边长向右长到 16:9 的宽度
 *    （所以视觉上是"向右展开"）。
 *  · 时长 1s（先按 1 秒，后续可调）。
 *  · 实现：三段 phase —— intro(1:1，无过渡) → run(切到最终宽度，带过渡) → done(去掉过渡)。
 *    ⚠️ 过渡属性不能在 run 的同一帧就被撤掉，否则宽度会"瞬变"，看不到动画。 */
function useIntroRatio(d: WorkbenchNodeData, nodeId: string) {
  const meta0 = (d.meta || {}) as Record<string, any>
  /* 只有「从没播过、用户也没定过比例」的节点才播。
     ⚠️ canPlay 必须在**首次渲染**就算出来 → 用它做 useState 的初值，
        这样节点**一出现就是 1:1**，不会先闪一下最终宽度再缩回去。 */
  /* ⚠️⚠️ **入场过渡动画已停用**（用户 2026-10-22：「上传内容的时候不需要出现过度动画」）。
     原来这里会在「新建 / 上传内容」时把节点宽度从 height（正方形 320）用 1 秒
     cubic-bezier 过渡到最终宽度 —— 上传时卡片会先变成方的、再横向拉过去。
     ✅ 现在一律 phase='none'：尺寸**立即到位**，不做任何过渡。
     （要恢复的话：删掉下面这个常量即可，播放逻辑原样保留着。） */
  const INTRO_ANIMATION_ENABLED = false

  const canPlay = INTRO_ANIMATION_ENABLED && !meta0.genRatio && !meta0.introRatioShown
  const [phase, setPhase] = useState<'none' | 'intro' | 'run' | 'done'>(
    () => (canPlay ? 'intro' : 'none'))
  const doneRef = useRef(false)
  useEffect(() => {
    if (doneRef.current) return
    doneRef.current = true
    if (!canPlay) return
    /* 落下"只播一次"的永久标记（用户 2026-10-21：
       刷新 / 重启后都不再出现这个效果）。 */
    try {
      window.dispatchEvent(new CustomEvent('node:update', {
        detail: { id: nodeId, patch: { meta: { ...meta0, introRatioShown: true } } },
      }))
    } catch { /* ignore */ }
    const t1 = window.setTimeout(() => setPhase('run'), 90)
    const t2 = window.setTimeout(() => setPhase('done'), 90 + 1000 + 60)
    return () => { window.clearTimeout(t1); window.clearTimeout(t2) }
  }, [])
  /* ⚠️ intro 与 run **都要带 transition**：
     浏览器只在「属性变化之前」就已经存在 transition 时才做过渡。
     若 transition 是和宽度变化同一帧加上去的，宽度会瞬变、看不到动画。 */
  const style: Record<string, string | number> | undefined =
    phase === 'none' ? undefined
      : phase === 'intro' ? { width: (d.height as number) || 320,
                              transition: 'width 1s cubic-bezier(.22, 1, .36, 1)' }
        : phase === 'run' ? { transition: 'width 1s cubic-bezier(.22, 1, .36, 1)' }
          : undefined
  return { phase, introStyle: style }
}

/** 视频节点：可发起生成，生成完成后展示播放器 */
export function VideoNode({ id, data, selected }: NodeProps) {
  const [vidFull, setVidFull] = useState(false)   // 视频全屏
  /* 节点创建时的 1:1 → 16:9 过渡（用户 2026-10-21） */
  const { introStyle: vidIntroStyle } = useIntroRatio(data as unknown as WorkbenchNodeData, id)
  /* ── 内联播放（2026-10-18 用户要求）────────────────────────────────
     · 鼠标移入卡片 → 自动播放；移出 → **结束播放并回到 00:00**；
     · 只显示四样：播放/暂停、当前秒数/总时长、进度条、音量 —— 且**只在悬停时**出现，
       默认状态完全不显示；
     · 浏览器原生 controls 全部关掉（用户截图里那两个图标就是画中画的
       画中画 + 远程播放/投屏），同时显式 `disablePictureInPicture` /
       `disableRemotePlayback` 兜底（Safari / 部分内核里单关 controls 仍会出现）。 */
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const [vPlaying, setVPlaying] = useState(false)
  /* 「点击锁定播放」：点击后鼠标移开也继续播，点空白处才结束（用户 2026-11-12）。
     ⚠️ 同时用 state + ref：state 驱动 effect 重跑，ref 给事件回调读**最新值**
        （stopOnLeave 是每次渲染新建的函数，但 effect 里的闭包会过期）。 */
  const [vLocked, setVLocked] = useState(false)
  const vLockedRef = useRef(false)
  const [vTime, setVTime] = useState(0)
  const [vDur, setVDur] = useState(0)
  const [vMuted, setVMuted] = useState(false)
  const [vVol, setVVol] = useState(1)
  const d = data as unknown as WorkbenchNodeData
  const rf = useReactFlow()      // 用于按视频原始比例回写节点宽度

  const edges = useEdges()
  const nodes = useNodes()
  const typeIdx = nodes.filter((n) => n.type === 'video')
    .findIndex((n) => n.id === id) + 1
  const meta = (d.meta || {}) as Record<string, any>
  const [genOpen, setGenOpen] = useState(false)
  /** 提示词放大浮层是否开着。开着时 composer 必须保留 ——
   *  否则在浮层里点输入框会让 React Flow 认为「点了画布」→ 取消选中 →
   *  composer 卸载 → 浮层跟着一起消失（用户报：点编辑毫无反应、
   *  内容同步不了、点一下就跳回画布）。 */
  const [promptExpanded, setPromptExpanded] = useState(false)
  /* 顶部放大按钮 → MentionEditor 的放大编辑（每次点击 +1） */
  const [expandSignal, setExpandSignal] = useState(0)
  /* 浮层内点发送 → 关闭浮层（每次 +1） */
  const [closeSignal, setCloseSignal] = useState(0)
  const [vidDim, setVidDim] = useState<{ w: number; h: number } | null>(null)  // 视频分辨率（标题右侧显示）
  const [genStart, setGenStart] = useState(0)     // 生视频开始时间（进度估算用）
  const [taskRunning, setTaskRunning] = useState(false)  // 已提交、豆包后台仍在生成
  /** 「点击生成」的**立即**反馈（用户要求：点了立刻看到生成中 + 进度，和图片节点一致）。
   *  ⚠️ 为什么不能只用 taskRunning：它要等 `POST /api/generate/video` 返回
   *  **再**等 TaskBadge 轮询到任务（每 3s 一轮）才显示 → 有 1.5~3s 空窗，
   *  期间界面毫无变化，用户会以为没点上（实测确实如此）。
   *  图片节点有 `genBusy` 立即态，视频节点原先没有 —— 现在补上。
   *  `submitting` 覆盖「请求还没回来」这段，`taskRunning` 覆盖「后台在跑」那段。 */
  const [submitting, setSubmitting] = useState(false)
  /** 点生成到进入生成中的这段空窗期，按耗时估算进度（与图片节点同一口径 45s） */
  /* 进度估算：**提交中**和**豆包在跑**都从 genStart 起算。
     ⚠️ 原来只写 `submitting ? genStart : 0` —— 那是旧设计（进度由 TaskBadge 那条文字报），
     改成卡片居中浮层后必须两段都算，否则浮层永远只有「生成中」没有百分比。 */
  /** 豆包在等用户去网页确认参数（要据此在遮罩胶囊里显示「打开豆包网页端」按钮，
   *  并**冻结进度条**）。⚠️ 必须声明在 vidPct 之前（下面要用它做冻结判据）。 */
  const [vidNeedsConfirm, setVidNeedsConfirm] = useState(false)
  /** 豆包侧的任务 id（open_confirm 接口要用它，不是本地 task id） */
  const [vidHubTaskId, setVidHubTaskId] = useState('')
  /* ⚠️ 豆包审核拦截信息（用户 2026-10-23：失败卡片要占满整个视频卡片，
     不再是「上面摄像头占位 + 下面一条失败条」）。由 TaskBadge 通过 onBlocked 上报。 */
  const [vidBlocked, setVidBlocked] = useState<{ kind: string; reason: string; taskId: string } | null>(null)
  /* 「返回编辑提示词」：把光标送回本节点的提示词输入框。
     ⚠️ 用 DOM 查（节点 id → composer 里的 textarea）：MentionEditor 没暴露 ref，
     DOM 查最省事也最稳。失败卡片和 TaskBadge 共用这一个。 */
  const vidEditPrompt = () => {
    /* ⚠️ 用户 2026-10-23：「点击编辑提示词后就恢复成正常样式单个摄像头的那个卡片，
       点击空白画布或者其他地方一样可以关闭 composer」。
       → 点按钮 = **清掉失败态**（卡面恢复成正常的摄像头空态）
         + 选中节点（composer 的显示条件之一是 selected）→ 再聚焦输入框。
       ✅ 不用额外的「强制打开」开关：composer 靠「选中」控制，
          点空白取消选中它就自己关上了（用户说「你改多了」）。 */
    setVidBlocked(null)
    try {
      rf.setNodes((nds: any[]) => nds.map((n: any) =>
        n.id === id ? { ...n, selected: true } : n))
    } catch { /* ignore */ }
    window.setTimeout(() => {
      const ta = document.querySelector(
        `.react-flow__node[data-id="${id}"] .node-composer textarea`,
      ) as HTMLTextAreaElement | null
      ta?.focus()
      ta?.scrollIntoView({ block: 'center', behavior: 'smooth' })
    }, 120)
  }
  /** 用户**已经确认过**（豆包已开始生成）→ 「打开豆包网页端」按钮该隐藏
   *  （用户 2026-10-18：确认开始生成视频后就消失，只留进度条）。
   *  ⚠️⚠️ 语义是「**曾经确认过**」，**不能**用「现在 needsConfirm=false」代替：
   *     任务刚提交时轮询还没回报，needsConfirm 本来就是 false ——
   *     用它当判据会让按钮**先出现又消失**，正好和用户要求相反。
   *  ✅ 只有真的收到「等你确认」→ 又收到解除，才置 true；置了就不复位。 */
  const [vidConfirmed, setVidConfirmed] = useState(false)
  const [vidOpening, setVidOpening] = useState(false)
  const [vidConfirmMsg, setVidConfirmMsg] = useState('')

  /* 视频生成进度。
   * ⚠️ `vidNeedsConfirm` 时**冻结**（用户 2026-10-18）：
   *   豆包在等用户确认参数的那一刻，它**根本没在生成** ——
   *   进度条却还在按耗时往上爬，看着像在跑、其实在干等。
   *   ✅ 冻结：进度停住；用户在豆包网页回复「开始生成」后 → 解冻，
   *      从冻结处继续涨（冻结的那段时间不计入生成耗时）。 */
  /* ⚠️⚠️ **「豆包真的开始生成」的时刻**（用户 2026-10-23：
     「前面先显示等待中，等到确定给豆包输入开始生成，再开始生成中」）。
     之前的进度是**从提交那一刻**就开始涨的 —— 豆包还在等用户确认参数时，
     进度条就已经在跑，看着像「白等」。
     ✅ 现在：提交后只显示「等待中」，等 TaskBadge 确认豆包真的开跑了
        （`onRunStart`），进度才从这个时刻开始涨。 */
  const [vidRunStart, setVidRunStart] = useState(0)
  const markVidRunStart = useCallback(() => {
    setVidRunStart((prev) => prev || Date.now())
  }, [])
  const vidShowGen = submitting || taskRunning

  /* 生视频进度上报到「生成进度中心」（供 AI 对话栏读取，用户 2026-10-18）。
     与图片节点同一套：effect 集中上报，不去改 generate/watchTask 的分支。
     ⚠️ effect 本身放在 `err`/`fileId` 声明**之后**（见下方），这里只留 ref。 */
  const vidTaskKeyRef = useRef('')
  const [taskId, setTaskId] = useState('')               // 后端任务 id（用于取消）
  /* ⚠️ 2026-10-21 用户实测：「点击取消生成后还在继续生成中」。
     原因：节点只靠每 1.5s 轮询本地任务表来判断是否结束，
     标签页在后台被浏览器节流时，轮询能拖到几十秒才跑一次 ——
     用户已经点了取消，节点还在「生成中 70s」。
     ✅ 日志面板点「取消生成」成功后会广播 `video:task-cancelled`，
        节点收到立刻退出生成态（轮询仍然保留，作为兜底）。 */
  useEffect(() => {
    const onCancelled = (ev: Event) => {
      const hid = String((ev as CustomEvent).detail?.hubTaskId || '')
      // 只响应对应这个节点的那条任务；拿不到 id 时不误伤别的节点
      if (hid && vidHubTaskId && hid !== vidHubTaskId) return
      runningTaskRef.current = false
      setSubmitting(false)
      setTaskRunning(false)
      setTaskId('')
      setGenStart(0)
      setVidRunStart(0)     // 取消 → 进度起点归零（下次提交重新开始）
      setErr('')
    }
    window.addEventListener('video:task-cancelled', onCancelled as EventListener)
    return () => window.removeEventListener('video:task-cancelled', onCancelled as EventListener)
  }, [vidHubTaskId])

  /** 点「确定生成」→ **把确认语发给豆包**（用户 2026-10-24：
   *  不想再跳去豆包网页打字，直接在画布里点一下就把确认发出去）。
   *  ⚠️ 后端 `confirm_params` 只在**用户主动点**时才代发消息 ——
   *     后台自动发会被豆包判人机验证、账号风控。
   *  ⚠️ 只**打开网页**、不代填「确认」—— 自动回复会被豆包判人机验证、账号风控。
   *  ⚠️ 用 hub 的任务 id（vidHubTaskId），不是本地 taskId：
   *    `open_confirm` 路由到 hub server，要的是 hub 里那个 id。
   *  ✅ 明确反馈：成功提示「已打开…」，失败给出原因（用户 2026-10-18）。 */
  const openDoubaoConfirm = async () => {
    if (!vidHubTaskId || vidOpening) return
    setVidOpening(true)
    setVidConfirmMsg('')
    try {
      const r = await api.post(`/api/hub/tasks/${vidHubTaskId}/confirm_params`, {})
      if (r?.ok) {
        /* ⚠️ 用户 2026-11-12：「视频日志有的前端页面就没必要显示了」。
           成功这句话已经由**后端写进视频日志**，节点上不再重复一遍
           （失败必须留着 —— 出错得让用户当场看见）。 */
        setVidConfirmMsg('')
      } else {
        setVidConfirmMsg(r?.error || '发送确认失败，请重试')
      }
    } catch (e) {
      setVidConfirmMsg(`发送确认失败：${(e as Error).message || e}`)
    } finally { setVidOpening(false) }
  }
  /** 轮询里判断「这一刻之前是否已经在生成态」，避免每轮都重设 taskId/genStart */
  const runningTaskRef = useRef(false)
  const [okMsg, setOkMsg] = useState('')           // 生成成功提示（与图片节点一致）
  const [prompt, setPrompt] = useState(meta.genPrompt || d.content || '')

  /* 预设附带的视频提示词：**严格照着 backend/assets/presets 那两张图的实际画面写**
       首帧 = 铺满卵石与浮木的海滩近景，左侧常绿林、远处淡青山脉，阴天柔光
       尾帧 = 礁石与浮木近景，开阔平静海面，远处覆雾的低岛，蓝天
     ⚠️ 别照着"想象"写 —— 用户 2026-10-20 指出「参考图和提示词的内容不符合」，
        必须先 Read 两张 jpg 看画面，再照着写。 */
  const PRESET_FRAME_PROMPT =
    '从铺满卵石与浮木的海滩近景开始，海浪轻轻漫过湿沙，' +
    '镜头缓慢抬升并向后拉远，掠过被海水浸湿的礁石，' +
    '最终停在开阔平静的海面与远处覆雾的低岛上，薄雾沿海平线缓缓散开，' +
    '阴天柔光逐渐转亮，蓝天与云层展开，冷蓝绿色调，自然纪录片质感，运镜平稳舒缓'

  /* ── 预设：首帧 / 首尾帧生成视频（用户 2026-10-20）────────────────────
     点一下自动：建参考图节点（用后端播种的两张素材图，**不消耗额度**）
     → 上下排开 → 首尾帧那两个再**打成一个组** → 连到本视频节点。
     做完自动选中视频节点，它的输入框里就能看到首帧/尾帧缩略图。 */
  const applyFramePreset = (mode: 'first' | 'firstlast') => {
    /** 新建的组矩形（仅 firstlast 用），供建完后把视野移过去 */
    let groupRect: { x: number; y: number; w: number; h: number } | null = null
    const me = rf.getNode(id)


    const vx = me?.position?.x ?? 0
    const vy = me?.position?.y ?? 0
    /* ⚠️ 图片节点的宽度由 **CSS 决定**（不是 data.width）——
       实测缩放 1 时固定渲染 **569 × 321**（素材是 16:9，569×9/16≈320）。
       容器必须按这个真实尺寸算，否则装不下子节点、看起来"没进组"。 */
    const IMG_W = 569, IMG_H = 321, GAP = 30, OFF_X = 620
    const stamp = Date.now().toString(36)
    const mkImg = (suffix: string, title: string, fileId: string, y: number) => ({
      id: `preset-${mode}-${stamp}-${suffix}`,
      type: 'image' as const,
      position: { x: vx - OFF_X, y },
      data: {
        title, content: '', fileId,
        /* ⚠️ `frameRole` 有两个用途（用户 2026-10-22）：
           ① 图片节点左上角显示「首帧 / 尾帧」角标；
           ② 组装生成参数时标明哪张是首帧、哪张是尾帧（传给模型）。 */
        meta: { touched: true, fromPreset: true,
                frameRole: suffix === 'a' ? 'first' : 'last' },
        width: IMG_W, height: IMG_H,
      },
    })
    const imgs = mode === 'first'
      ? [mkImg('a', '首帧', 'preset-frame-start', vy)]
      : [mkImg('a', '首帧', 'preset-frame-start', vy),
         mkImg('b', '尾帧', 'preset-frame-end', vy + IMG_H + GAP)]

    /* ⚠️⚠️ **分组容器必须按"渲染后的真实尺寸"算，不能用预设的 IMG_W/IMG_H**。
       实测：图片节点带内容时实际渲染宽 **455**（不是我给的 340），
       容器按 340 算 → 容器比子节点窄 → 看起来"没进组"。
       ✅ 分两步：① 先把图片节点放进去；② 等 React Flow 量完尺寸
       （node.measured）再套容器 —— 与手动 Ctrl+G 走的是同一套数据。 */
    /* ⚠️ sourceHandle/targetHandle 必须给 **null**（默认端口没有 id）；
       填 'out'/'in' 会挂不上 —— 连线不渲染但接口照样 200。 */
    /* ⚠️⚠️ **连线目标是「组内新建的视频节点」**，不是原来那个
       （用户 2026-10-22：「我需要的就是两个视频节点」——
        组里新建一个带参考图的视频节点，**原视频节点保留在原地、不连线**）。 */
    const newVidId = `preset-vid-${stamp}`
    /* ⚠️⚠️ **两个模式都连到「组内新建的视频节点」**（用户 2026-10-22：
       「首帧生成视频跟首尾帧创作方式一样，都是创建组，
         参考略缩图备注首帧，生成视频传输的时候也需要传输首帧」）。
       之前首帧模式连的是**原视频节点**、而且不建组 —— 所以：
         ① 首帧图没进组、② 组内新视频节点拿不到参考图 → 生成时传不出首帧。
       ✅ 改成两条路径完全一致：建组 + 组内新视频节点 + 图连到它。
       这样首帧图会作为该节点的参考图（connectedImages）**自动传给豆包**。 */
    const edgeTarget = newVidId
    const edges = imgs.map((im, i) => ({
      id: `preset-edge-${mode}-${stamp}-${i}`,
      source: im.id, target: edgeTarget,
      sourceHandle: null as string | null,
      targetHandle: null as string | null,
    }))

    {
      /* ⚠️⚠️ **必须一次 setNodes 写完**，不能"先建节点、等 60ms 再套容器"。
         实测那样第二次写会撞上 `409 Conflict`（保存时 baseRevision 过期），
         前端随即回滚整张图 → 刚建的图片节点**全部消失**。
         ✅ 所以容器尺寸直接按上面的真实渲染尺寸（569×321）算，一次写到位。

      ⚠️⚠️⚠️ **视频节点必须也进组**（用户 2026-10-22：
         「点击后应该新建一个组，组里面两个图片节点一个视频节点连线起来，
           当前的效果是组里面两个图片连接到**原有的**视频节点」）。
         正确形态：一个组 = 2 张参考图（左列上下）+ 1 个视频节点（右列），
         视频节点**属于这个组**（parentId = gid），而不是孤零零留在组外。
      布局（实测渲染尺寸：图片 569×321、视频 620×348）：
         ┌──────────── 组 ────────────┐
         │ [首帧 569×321]   [视频      │
         │                  620×348]  │
         │ [尾帧 569×321]              │
         └────────────────────────────┘
        组的位置反算成「视频节点保持原来的屏幕位置」→ 用户看不到跳变。 */
      const VID_W = 620, VID_H = 348
      /* ⚠️⚠️ **布局按 LibTV 的组参考图**（用户 2026-10-22 给了两张截图）：
         · 「首尾帧生成视频」：图片列在左（首帧上、尾帧下），视频节点在右、**垂直居中**；
           图片与视频之间留**较宽的间距**（LibTV 图1 里约占图片宽 23%）。
         · 「首帧生成视频」：**首帧图在左下角、视频节点在右上角**（LibTV 图2），
           中间留一段空白。
         → GAP_X 从 60 提到 **120**（= 图片宽 569 的 21%，贴近 LibTV 比例）。 */
      const PAD = 40, GAP_X = 120
      /* ⚠️⚠️ **要额外留出两行标题的空间**（用户 2026-10-22：「要把标题展示出来」
         +「当前效果是重叠起来了」）：
           · HEAD_H  —— **组自己的标题条**（.group-node-head，absolute top:0，高约 30px）
             压在组的顶部，不留位置的话**第一张图的标题会压在组标题条上**；
           · TITLE_H —— **子节点自己的标题行**（.node-title，在卡片**上方**约 22px）
             → 尾帧的标题正好落在「首帧图」和「尾帧图」之间，所以两图之间
               也要多留出 TITLE_H，否则尾帧标题会压到尾帧图/首帧图上。 */
      const HEAD_H = 30, TITLE_H = 26
      const gw = PAD * 2 + IMG_W + GAP_X + VID_W
      const isFirstOnly = imgs.length === 1
      /* 组高：首尾帧 = 两图叠起来（各带标题行）；首帧 = 视频在上 + 间距 + 图在下 */
      const gh = isFirstOnly
        ? PAD * 2 + HEAD_H + TITLE_H * 2 + VID_H + GAP_X + IMG_H
        : PAD * 2 + HEAD_H + TITLE_H * 2 + IMG_H * 2 + GAP
      const vidRelX = PAD + IMG_W + GAP_X
      /* 视频节点：首尾帧垂直居中；首帧模式在**右上角**（图在左下） */
      const vidRelY = isFirstOnly
        ? PAD + HEAD_H + TITLE_H
        : PAD + (gh - PAD * 2 - VID_H) / 2
      /* ⚠️ **整组放在原视频节点的左侧**（中间留 60px 间隙），不能按「原视频位置反算」——
         因为原视频节点现在**保持不动**，反算会让组把它整个盖住。
      ⚠️⚠️ **可以重复创建**（用户 2026-10-22：「按钮能再点，不是不能继续创建」），
         所以第 N 个组要**往下错开**（每个 = 组高 + 60 间隙），否则新组会把旧组整个盖住。 */
      /* 组名按模式区分（首帧 / 首尾帧），计数也按**各自的组名**算错开位置 */
      const groupTitle = mode === 'first' ? '首帧生成视频' : '首尾帧生成视频'
      const groupCount = rf.getNodes().filter((n) =>
        (n.data as { title?: string } | undefined)?.title === groupTitle).length
      /* ⚠️⚠️ **组的位置：放在原视频节点的「正下方」并水平居中**（用户 2026-10-22：
         「组的位置应该创建在原本视频节点的附近位置，而不是创建在离视频节点远远处」）。
         之前是 `gx = vx - gw - 60`（组整个放到左边）→ 组中心离视频节点中心有 1000+px，
         看起来像两个不相干的东西。
         ✅ 现在：组中心 = 视频节点中心（水平），组顶 = 视频节点底 + 60px（垂直）；
            重复创建时第 N 个组继续往下错开（不叠在一起）。 */
      const gx = vx + (VID_W - gw) / 2
      /* ⚠️ 垂直间距 60 → **24**（用户 2026-10-22：「视频节点创的组需要创建在下方一点的位置，
         创的距离太远了」） */
      const gy = vy + VID_H + 24 + groupCount * (gh + 24)
      const gid = `gpreset${stamp}`
      groupRect = { x: gx, y: gy, w: gw, h: gh }
      rf.setNodes((nds) => [
        /* ⚠️ **原视频节点保持原地不动**（用户 2026-10-22：「原本那个就不用连线了」，
           两个视频节点共存：组里一个新的负责生成，原的留着不接线）。 */
        ...nds.map((n) => ({ ...n, selected: n.id === newVidId })),
        {
          id: gid, type: 'group' as const,
          position: { x: gx, y: gy },
          style: { width: gw, height: gh },
          data: { title: groupTitle, colorKey: 'gray', childCount: imgs.length + 1 },
          selectable: true, draggable: true,
          className: 'canvas-group-node',
          zIndex: 0,
        },
        ...imgs.map((im, i) => ({
          ...im,
          parentId: gid,
          /* ⚠️ 有 parentId 之后，position 必须是**相对容器**的坐标。
             ⚠️ 首帧模式（只有 1 张图）→ 放**左下角**（LibTV 图2 的布局）；
               首尾帧模式 → 左列竖排（首帧上、尾帧下）。 */
          position: isFirstOnly
            ? { x: PAD, y: gh - PAD - IMG_H - TITLE_H }
            : { x: PAD, y: PAD + HEAD_H + TITLE_H + i * (IMG_H + GAP + TITLE_H) },
        })),
        /* 组内**新建**的视频节点（与原视频节点并存）。
           ⚠️⚠️ **提示词写在这个新节点上**（用户 2026-10-22：
              「提示词应该写在组里面的那个视频节点，而不是之前那个节点」）。
              字段与 VideoNode 初始化一致：`meta.genPrompt`（见 `useState(meta.genPrompt || ...)`）。 */
        {
          id: newVidId, type: 'video' as const,
          parentId: gid,
          position: { x: vidRelX, y: vidRelY },
          selected: true,
          data: { title: '视频节点', content: '', width: VID_W, height: VID_H,
                  meta: { genPrompt: PRESET_FRAME_PROMPT } },
        },
      ] as never[])
    }
    /* ⚠️ 只写一次！之前这里连着写了两遍 → 每条边重复两次（实测 4 条边 = 2×2） */
    rf.setEdges((eds) => [...eds, ...edges as never[]])

    /* 顺手把**视频提示词**也填上（用户 2026-10-20：要「结合参考图的内容」）。
       文案照着两张素材实际画面写：首帧是浪花扑向沙滩的近景，
       尾帧是开阔海湾与礁石的中远景（同一位作者的海岸系列图）。 */
    /* ⚠️ 提示词**统一写进组内新建的视频节点**（`meta.genPrompt`，见上面建组处）。
       首帧模式原本写回**原**节点 —— 但原节点已经不参与连线了，写在那儿没用。 */

    /* ⚠️ 行首的 `(` 会被当成**上一句的返回值**继续调用（ASI 陷阱）：
       上一句 `setPrompt(...)` 返回 void → TS 报
       「This expression is not callable. Type 'void' has no call signatures.」
       ✅ 必须用分号开头断开。 */
    /* ⚠️ 组宽 1329，加上右侧**保留的原视频节点**，整体常超出视口 —— 用户看不全。
       ✅ 建完 fitView 到「新组 + 原视频节点」两个对象上（padding 0.12），
          保证两个视频节点同屏可见；maxZoom 1 避免把它们放得过大。 */
    if (groupRect) {
      const gr = groupRect
      window.setTimeout(() => {
        try {
          rf.fitView({ nodes: [{ id: `gpreset${stamp}` }, { id }],
                       padding: 0.12, maxZoom: 1, duration: 300 })
        } catch { /* 忽略 */ }
      }, 300)
    }
    ;(window as unknown as { flashToast?: (m: string) => void })
      .flashToast?.(mode === 'first' ? '已创建首帧参考图' : '已创建首尾帧参考图')
  }

  // 外接模型（custom:<id>）走用户自己的 API；其余走豆包 hub
  // 外接模型（设置 → 模型与账号里添加的），供图片 / 视频节点共用
  const [extModels, setExtModels] = useState<{ id: string; name: string; model: string; kind: string }[]>([])
  useEffect(() => {
    api.get('/api/custom-models')
      .then((r: any) => {
        const list = (r.models || [])
        setExtModels(list)
        /* 外接视频模型异步到达后，若这个节点还没定过模型，补一次推荐。
           ⚠️ 原来这里有个 `!localStorage.getItem('videoModel')` 的门槛 ——
              用户只要**曾经**手动选过一次视频模型，之后就**永远不再推荐**，
              于是「上次用外接模型 → 这次还是豆包」（用户 2026-10-21 报障）。
           ✅ 门槛改成「这个节点自己没定过模型，且用户本轮没手动选过」。 */
        try {
          if (!meta.genModel && !vidPickedRef.current) {
            const cands = VIDEO_MODELS.map((m) => m.value)
              .concat(list.filter((m: any) => m.kind === 'video').map((m: any) => `custom:${m.id}`))
            setModel((cur) => recommendModel(cands, cur))
          }
        } catch { /* ignore */ }
      })
      .catch(() => setExtModels([]))
  }, [])
  const [duration, setDuration] = useState(meta.genDuration || 10)
  /* ⚠️⚠️ 进度条预估时长 —— **按时长拟合**（用户 2026-10-24 实测定标，两单）：
       5 秒视频 → 生成 147 秒
      10 秒视频 → 生成 259 秒
     → 拟合 t ≈ 35 + 22.4 × 时长（两个点都落在 5% 内）。
     原来写死 45 秒：40 多秒就冲到 96% 封顶，然后干等 3 分半
     → 用户看到的就是「卡在 96% 不动」。
     ⚠️ 只有 2 个样本，后续换模型/时长档位要复测：
        `.venv/Scripts/python.exe tests/measure_gen_duration.py`
        （读完成日志里的「生成耗时 X 秒」，输出中位数）。
        样本多了就把这里的两个常数（35 / 22.4）按拟合结果更新。 */
  const vidEstimate = Math.round(35 + 22.4 * duration)
  const vidPct = useGenPct(vidRunStart, vidEstimate)

  // 参数面板（对齐 LibTV 视频节点：比例/清晰度/时长/音频/数量）
  const [vidClarity, setVidClarity] = useState(meta.genClarity || '720P')
  const [vidAudio, setVidAudio] = useState(!!meta.genAudio)
  const [vidCount, setVidCount] = useState<number>(meta.genCount || 1)
  const [vidParamOpen, setVidParamOpen] = useState(false)
  /* ⚠️ 默认生成方式 = **文生视频**（用户 2026-10-22：「视频节点默认生成方式为文生视频」）。 */
  const [vidMode, setVidMode] = useState('t2v')
  const [vidModeOpen, setVidModeOpen] = useState(false)
  const [vidModelOpen, setVidModelOpen] = useState(false)
  /* 鼠标悬停在哪张参考图上 → 在它上方弹出放大预览（与图片节点同一套） */
  const [hoverRef, setHoverRef] = useState<{ fid: string; x: number } | null>(null)
  /* 悬停「文本节点」胶囊 → 上方弹出**圆角正方形**的内容预览（用户 2026-10-18） */
  const [textHover, setTextHover] = useState<{ id: string; x: number } | null>(null)
  /* LibTV「全能参考」面板：composer 底栏胶囊 或 输入框里打 @ 都会打开。
     锚点元素存在时才挂面板（useAnchoredPopup 负责 fixed 定位 + 点外部关闭）。 */
  const [refPickAnchor, setRefPickAnchor] = useState<HTMLElement | null>(null)
  const [refPickOpen, setRefPickOpen] = useState(false)
  /** 提示词输入框句柄（插入引用令牌走光标处） */
  const vidPrompt = useRef<RefPromptHandle | null>(null)
  /* ⚠️ ref 回调必须**稳定**：直接写 `ref={setRefPickAnchor as unknown as (el) => void}`
     每次渲染都是新函数 → React 会先回调(null)、再回调(元素)，
     面板锚点被置空 → 面板在任意一次 setState 后直接消失（点素材「没反应」就是这个）。*/
  const pickAnchorRef = useCallback((el: HTMLElement | null) => { setRefPickAnchor(el) }, [])
  /* 参考行容器（预览的定位基准）：上方空间不够时预览自动改为向下弹，
     否则节点在画布上方时预览被推出视口顶部 → 用户看到「鼠标靠近没反应」。*/
  const [refRowEl, setRefRowEl] = useState<HTMLDivElement | null>(null)
  const refRowRef = useCallback((el: HTMLDivElement | null) => { setRefRowEl(el) }, [])
  const refZoomDir = useRefZoomFlip(refRowEl, { w: 190, h: 190 })
  /* composer 收起（取消选中）时把三个弹层一起收掉。
     composer 是条件渲染的、但**弹层开关的状态留在组件里** —— 不在这里收，
     重新选中节点时它们会「自己又开着」，很突兀。
     同时把 genOpen 也收掉：它是「给已有视频重新生成」时临时叫出输入框用的。 */
  useEffect(() => {
    if (!selected) setGenOpen(false)
    if (!selected && !genOpen) {
      setVidParamOpen(false); setVidModeOpen(false); setVidModelOpen(false)
    }
  }, [selected, genOpen])
  const [ratio, setRatio] = useState(meta.genRatio || '16:9')
  /* 参数面板里选了比例（如 4:3）→ **节点框立刻变成那个比例**（用户要求）。
     做法与图片节点一致：写 meta.genRatio + meta.sizedByRatio，并把节点宽高按比例改掉
     —— 保持高度、宽度按比例算，宽度夹在 260~760 之间（免得 9:16 拉出几千像素宽）。
     只有「用户选的比例」才这么干；上传进来的视频仍按**视频原始比例**贴合。 */
  /* 「这个节点框的尺寸是用户选的比例定出来的」——
     判据直接用**节点宽高比 == 所选比例**，不再依赖一个 sizedByRatio 标记。
     踩坑：那个标记和下面 400ms 防抖的 meta 落库 effect 互相覆盖 ——
     渲染里 `metaLiveRef.current = meta` 会把外部刚写的 meta 又盖回旧快照，
     标记随机丢失（选 16:9 时因为 state 没变、effect 不重跑，最容易丢）。
     用尺寸自证就稳定了：比例和尺寸都是我们自己写的，落库顺序不影响判断。 */
  const ratioNum = (v?: string) => {
    const m = /^(\d+):(\d+)$/.exec(v || '')
    return m && +m[2] ? +m[1] / +m[2] : 0
  }
  const pickedRatio = ratioNum((meta as Record<string, unknown>).genRatio as string)
  const nodeRatio = (d.width as number) / (d.height as number)
  const sizedByRatio = !!pickedRatio && !!nodeRatio
    && Math.abs(nodeRatio - pickedRatio) <= 0.02
  const pickRatio = (v: string) => {
    setRatio(v)
    const [rw, rh] = v.split(':').map(Number)
    if (!rw || !rh) return
    const r = rw / rh
    const curH = (d.height as number) || 320
    let w = Math.round(curH * r)
    let h = curH
    if (w < 260) { w = 260; h = Math.round(w / r) }
    else if (w > 760) { w = 760; h = Math.round(w / r) }
    // 顶层 width/height 决定**渲染**尺寸；data.width/height 才是**落库 + 重载**用的
    // （persistGraph 只序列化 data）—— 两个都要写。
    rf.setNodes((nds) => nds.map((n) => (n.id === id
      ? { ...n, width: w, height: h, data: { ...n.data, width: w, height: h } }
      : n)))
    window.dispatchEvent(new CustomEvent('node:update', {
      detail: { id, patch: { width: w, height: h, meta: { ...meta, genRatio: v } } },
    }))
  }
  const defaultVideoModel = useApp((s) => s.videoModel)   // 设置页里配置的默认模型
  // 同样按使用频率推荐（候选 = 内置视频模型 + 外接视频模型），
  // 没有历史时才用设置页那一项。
  /* 用户在本节点手动选过模型（外接模型补推荐时不能覆盖用户的选择） */
  const vidPickedRef = useRef(false)
  const [model, setModel] = useState(() => {
    const saved = meta.genModel
    if (saved) return saved
    const cands = VIDEO_MODELS.map((m) => m.value)
    return recommendModel(cands, defaultVideoModel)
  })
  // 外接模型（custom: 前缀）走用户自己的 API；其余走豆包 hub
  const provider = model?.startsWith('custom:') ? 'custom' : 'doubao'
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [fileId, setFileId] = useState(d.fileId || '')
  // 视频生成进度改由节点底部的 TaskBadge 统一报（服务端真实文案 + 账号 + 失败原因），
  // composer 里那份估算百分比浮层已移除，避免同一个节点上两处重复反馈。

  /* 生视频进度上报 → 「生成进度中心」（供 AI 对话栏读取，用户 2026-10-18）。
     ⚠️ 必须放在这里：effect 依赖 err / fileId，得等它们声明完再用。
     视频节点没有 `name`，用提示词首句当标题，避免通知里显示成干巴巴的「视频生成」。 */
  useEffect(() => {
    /* ⚠️ 与图片节点同一个坑：`taskRunning` 在提交后就交给 watchTask 管了，
       这里用 `taskId || submitting || taskRunning` 作为「在跑」的判据，
       否则会在 POST 返回的瞬间被判成失败收尾。 */
    const on = !!taskId || submitting || taskRunning
    if (on) {
      if (!vidTaskKeyRef.current) {
        vidTaskKeyRef.current = genStartTask({
          nodeId: id, kind: 'video',
          title: (prompt || d.title || '视频生成').slice(0, 40),
        })
      }
      genPushProgress(vidTaskKeyRef.current, vidPct)
    } else if (vidTaskKeyRef.current) {
      if (fileId) genFinishTask(vidTaskKeyRef.current, { fileId })
      else genFailTask(vidTaskKeyRef.current, err || '生成失败')
      vidTaskKeyRef.current = ''
    }
  }, [taskId, submitting, taskRunning, vidPct, id, fileId, err, prompt, d.title])
  useEffect(() => () => genDropTask(id), [id])
  const [accountHint, setAccountHint] = useState('')
  // 生成前处理：让用户勾选要自动替换/精简的项
  const [showClean, setShowClean] = useState(false)
  const [cleanNames, setCleanNames] = useState(true)
  const [cleanBrands, setCleanBrands] = useState(true)
  const [dropRefs, setDropRefs] = useState(false)
  const [shorten, setShorten] = useState(false)
  const metaRef = useRef(meta)
  metaRef.current = meta

  // 点击画布空白处时收起展开面板，回到默认只显示视频；
  // 底部 Dock 的主按钮会派发 node-panel:open 来打开选中节点的面板
  useEffect(() => {
    const close = () => setGenOpen(false)
    const open = (e: Event) => { if ((e as CustomEvent).detail === id) setGenOpen(true) }
    window.addEventListener('video-node:close', close)
    window.addEventListener('node-panel:open', open)
    return () => {
      window.removeEventListener('video-node:close', close)
      window.removeEventListener('node-panel:open', open)
    }
  }, [id])

  // 打开生成面板时读取豆包账号池，提示本次预计使用的账号
  useEffect(() => {
    if (!genOpen) return
    let stop = false
    const load = async () => {
      try {
        const r = await api.get('/api/hub/state')
        if (stop) return
        const accounts = (r.accounts || []) as {
          id: string; nickname?: string; available?: boolean; logged_in?: boolean; quota_remaining?: number
        }[]
        // 按 acc01 → acc02 → … 自然排序
        const sorted = [...accounts].sort((a, b) =>
          a.id.localeCompare(b.id, undefined, { numeric: true }))
        const lines = sorted.map((a) => {
          const name = a.nickname || a.id
          const quota = a.quota_remaining ?? 0
          if (!a.logged_in) return `${a.id}（${name}，未登录）`
          if (quota <= 0) return `${a.id}（${name}，今日额度已用完）`
          return `${a.id}（${name}，余量 ${quota} 次）`
        })
        const usableCount = sorted.filter((a) => a.logged_in && a.available && (a.quota_remaining ?? 0) > 0).length
        const exhausted = sorted.filter((a) => a.logged_in && (a.quota_remaining ?? 0) <= 0)
        let hint = `豆包额度按 acc01→acc02→… 排序：\n${lines.join('\n')}`
        if (usableCount === 0) hint += '\n暂无可用额度，请先补充/登录账号'
        else if (exhausted.length > 0) hint += `\n${exhausted.map((a) => `${a.id}（${a.nickname || a.id}）今日额度已用完`).join('、')}`
        setAccountHint(hint)
      } catch {
        if (!stop) setAccountHint('无法获取豆包账号状态')
      }
    }
    load()
    return () => { stop = true }
  }, [genOpen])

  // 实时读取上游连线：文本节点作为提示词，图片节点作为参考图
  const connectedRefs = edges
    .filter((e) => e.target === id)
    .map((e) => nodes.find((n) => n.id === e.source))
    .filter((n): n is NonNullable<typeof n> => !!n)
  const connectedTexts = connectedRefs
    .filter((n) => n.type === 'text' && (n.data as WorkbenchNodeData).content)
    .map((n) => ({ ...n, data: n.data as WorkbenchNodeData }))
  /* ⚠️⚠️ **按连线数量判断各生成方式能不能用**（用户 2026-10-22 给的规则）：
       · 文生视频  无要求
       · 全能参考  图片/视频节点 1~15 个
       · 图生视频  图片节点 至少 1 个
       · 首尾帧    图片节点 1~2 个
       · 图片参考  图片节点 1~9 个
     判据是**连线的节点个数**（连上就算，不看节点里有没有内容）。 */
  const upSrcCounts = useMemo(() => {
    const srcIds = new Set(edges.filter((e) => e.target === id).map((e) => e.source))
    let img = 0, vid = 0
    for (const n of nodes) {
      if (!srcIds.has(n.id)) continue
      if (n.type === 'image') img++
      else if (n.type === 'video') vid++
    }
    return { img, vid }
  }, [edges, nodes, id])
  const vidModeOk = useMemo(() => {
    const out: Record<string, boolean> = {}
    for (const m of VID_MODES) {
      out[m.key] = (VID_MODE_RULES[m.key] || (() => true))(upSrcCounts.img, upSrcCounts.vid)
    }
    return out
  }, [upSrcCounts])
  /* 当前选的方式在连线变化后不再满足要求 → 回落「文生视频」（它永远可用） */
  useEffect(() => {
    if (vidModeOk[vidMode] === false) setVidMode('t2v')
  }, [vidMode, vidModeOk])

  const connectedImages = connectedRefs
    .filter((n) => n.type === 'image' && (n.data as WorkbenchNodeData).fileId)
    .map((n) => ({ ...n, data: n.data as WorkbenchNodeData }))

  /* 视频节点有两路参考图：**连线过来的**（connectedImages，自动）+ **手动加的**（meta.refImages，
     从「全能参考」面板里挑）。两者合并去重后才是真正发出去的 refIds。 */
  // 手动加的参考图带**角色**：人物 / 背景 / 音频（决定往提示词插什么令牌）
  const [refItems, setRefItems] = useState<{ id: string; role: RefRole }[]>(
    (meta.refItems as { id: string; role: RefRole }[]) || [])
  const saveRefItems = (next: { id: string; role: RefRole }[]) => {
    setRefItems(next)
    window.dispatchEvent(new CustomEvent('node:update', {
      detail: { id, patch: { meta: { ...meta, refItems: next,
        refImages: next.map((r) => r.id) } } },   // refImages 保留兼容旧数据
    }))
  }
  const extraRefs = refItems.map((r) => r.id)
  const roleOf = (fid: string): RefRole => refItems.find((r) => r.id === fid)?.role || 'person'
  const setRole = (fid: string, role: RefRole) =>
    saveRefItems(refItems.map((r) => (r.id === fid ? { ...r, role } : r)))
  /* ⚠️⚠️ **这里不要过滤占位 fileId**（用户 2026-10-22：「视频节点的 composer 没有缩略图」）。
     首帧/首尾帧预设建出来的图片节点，初始 fileId 是**假的占位值**
     （`preset-frame-start` / `preset-frame-end`）—— 用户还没往里上传真图。
     ⚠️⚠️ 但**视频节点的参考缩略图正是用 `allRefIds` 渲染的**！
        我之前为了「生成时不传假 id」在这里过滤 → **占位图连缩略图都不显示了**
        （两个改动打架，用户报的就是这个）。
     ✅ 正确做法：**渲染保持完整**（占位也画出来，用户能看到"首帧/尾帧的位置"），
        **只在真正发给豆包时过滤**（见下面的 refsToSend）。 */
  const upstreamIds = connectedImages.map((im) => im.data.fileId)
  const allRefIds = [...new Set([...upstreamIds, ...extraRefs])]
  /** 素材的默认角色：音频素材 → 参考音频，其余 → 参考人物 */
  const roleForAsset = (fid: string): RefRole =>
    (assetsKindRef.current[fid] === 'audio' ? 'audio' : 'person')
  const assetsKindRef = useRef<Record<string, string>>({})
  useEffect(() => {
    fetch('/api/files').then((r) => r.json()).then((res) => {
      const m: Record<string, string> = {}
      ;(res.files || []).forEach((f: { id: string; kind: string }) => { m[f.id] = f.kind })
      assetsKindRef.current = m
    }).catch(() => { /* 忽略 */ })
  }, [])
  const addExtraRef = (fid: string) => {
    if (extraRefs.includes(fid)) { appendPromptRef(fid, allRefIds); return }
    const nextIds = [...new Set([...allRefIds, fid])]
    saveRefItems([...refItems, { id: fid, role: roleForAsset(fid) }])
    // ⚠️ 序号必须按「加入之后」的顺序算：此刻 state 还没更新，
    // 直接查 allRefIds 会查不到刚加的 fid，令牌就插不进去了。
    appendPromptRef(fid, nextIds)
  }
  /** 加完参考图往提示词里插**对应角色**的令牌：人物→@图片N，背景→@背景N，音频→@音频N */
  const appendPromptRef = (fid: string, order?: string[]) => {
    const i = (order || allRefIds).indexOf(fid)
    if (i < 0) return
    const role = REF_ROLES.find((r) => r.key === roleOf(fid)) || REF_ROLES[0]
    const token = `@${role.token}${i + 1}`
    // 有输入框句柄就在**光标处**插入（用户在文本中间选参考图，不会被甩到末尾）
    if (vidPrompt.current?.insertToken) vidPrompt.current.insertToken(token)
    else setPrompt((prev) => appendTokenKeepingAt(prev, token))
  }
  const removeExtraRef = (fid: string, alsoStripText = true) => {
    saveRefItems(refItems.filter((r) => r.id !== fid))
    if (alsoStripText) {
      const idx = allRefIds.indexOf(fid)
      if (idx >= 0) setPrompt((prev) => stripRefTokens(prev, idx + 1))
    }
  }
  /** 原子引用标签被删 → 同步解绑。连线来的参考图不能在这里删（要删连线），
      只提示一句；手动加的才真移除。素材库原图一律保留。 */
  const unbindRefToken = (t: RefTok) => {
    const fid = allRefIds[t.n - 1]
    if (!fid) return
    if (upstreamIds.includes(fid)) {
      (window as unknown as { flashToast?: (m: string) => void }).flashToast?.('这张参考图来自连线，请删掉连线再移除')
      return
    }
    removeExtraRef(fid, false)
  }
  const vidDrag = useRefRowDrag(allRefIds, (from, to) => {
    // 连线来的参考图不可改（它跟着连线），只能重排手动加的那部分
    if (upstreamIds.includes(from) || upstreamIds.includes(to)) return false
    return moveExtraRef(from, to)
  })
  const moveExtraRef = (from: string, to: string) => {
    const next = [...refItems]
    const fi = next.findIndex((r) => r.id === from)
    const ti = next.findIndex((r) => r.id === to)
    if (fi < 0 || ti < 0) return false
    next.splice(fi, 1)
    next.splice(fi < ti ? ti - 1 : ti, 0, ...[refItems[fi]])
    if (next.every((v, i) => v.id === refItems[i].id)) return false
    saveRefItems(next)
    return true
  }
  // 打开生成面板：若提示词为空且上游连了文本节点，自动带入（免去手动点选）
  const openGen = () => {
    if (!prompt.trim() && connectedTexts.length > 0) {
      setPrompt(connectedTexts.map((n) => n.data.content).join('\n\n'))
    }
    setGenOpen(true)
  }

  /* 上游文本节点的内容 → 自动带进输入框。
     ⚠️ 以前只在 `openGen()`（点生成/魔杖）里带，而**选中节点直接弹 composer**
     这条路径不带 —— 界面明明写着「已读取 1 个文本节点」，输入框却是空的，
     用户当然认为「读取不到」（实测复现）。
     现在挂载/上游变化时补一次；**只在输入框为空时填**，绝不覆盖用户写的东西。
     「发送时会不会重复」不在这里判断 —— 那边按「输入框是否已包含上游全文」判，
     见 generate() 里的说明。 */
  // key 里带上内容长度：上游文本被**改写**时也要能跟上（用户此时若还没动过输入框）
  const upstreamTextKey = connectedTexts
    .map((n) => `${n.id}:${((n.data.content as string) || '').length}`).join('|')
  useEffect(() => {
    const src = connectedTexts.map((n) => (n.data.content as string) || '')
      .filter(Boolean).join('\n\n')
    if (!src) return
    // 只在输入框为空时填，用户写过就一个字都不动
    setPrompt((cur) => (cur.trim() ? cur : src))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [upstreamTextKey])

  // 持久化生成参数：刷新/重新打开节点后仍能看到提示词、模型、比例、秒数
  //
  // ⚠️ 这里必须读 **最新** 的 meta，不能用上面那个闭包里的 `meta`：
  // 闭包里的 meta 是本次渲染进入 effect 时的快照，而 `meta` 并不在依赖数组里。
  // 于是「刚加进全能参考的 refItems」会被这份过期快照整个盖掉 ——
  // 表现是：面板里参考图在、令牌也插进了提示词，但 meta.refItems 落库为 undefined，
  // 刷新后参考图全没了（提示词反而存住了，因为 genPrompt 是这份 effect 自己写的）。
  const metaLiveRef = useRef(meta)
  metaLiveRef.current = meta
  useEffect(() => {
    const t = setTimeout(() => {
      window.dispatchEvent(new CustomEvent('node:update', {
        detail: {
          id,
          patch: {
            meta: {
              ...metaLiveRef.current,
              genPrompt: prompt,
              genProvider: provider,
              genDuration: duration,
              genRatio: ratio,
              genModel: model,
              // 参数胶囊的选择也要落库：否则刷新后回到默认值，
              // 用户会以为「我选的又变了」（这几个在初始化时是读 meta.gen* 的）。
              genClarity: vidClarity,
              genAudio: vidAudio,
              genCount: vidCount,
            },
          },
        },
      }))
    }, 400)
    return () => clearTimeout(t)
  }, [prompt, duration, ratio, model, vidClarity, vidAudio, vidCount])

  // 时长统一 4-30 秒（用户要求）：**不再**因为切回 2.0 就把 >10 秒拉回 10 秒。
  // 之前那条 effect 会把用户选好的 15 秒悄悄改成 10，属于「选了又变」。
  // 只有越界（<4 或 >30）才夹回来。
  useEffect(() => {
    if (duration > 30) setDuration(30)
    else if (duration < 4) setDuration(4)
  }, [duration])

  // 生成轮询：无论当前是否已有视频，都持续检查该节点是否已有完成的任务并回填
  useEffect(() => {
    let stop = false
    const tick = async () => {
      try {
        const r = await api.get(`/api/tasks?canvas_id=${(window.location.hash.match(/#\/c\/([a-z0-9]+)/) || [])[1]}`)
        /* ⚠️ 原先这里**只查 done**（`x.status === 'done'`），
           失败/取消的任务查不到 → `taskRunning` 永远不复位 →
           「生成中」进度条会一直转下去（用户实测「点了没反应、也不报错」）。
           现在一并把 failed / cancelled 查出来并退出生成态。 */
        /* ⚠️⚠️⚠️ **只看这条节点的「最新一条」任务**（`/api/tasks` 已按 created_at DESC 返回）。
           原来是把这个节点的**所有历史任务**混进 `mine`，然后
             `bad = mine.find(failed||cancelled)` → **只要命中任意一条旧的 failed 就直接 return**
           → 后面「回填 done 结果」的分支**永远走不到**。

           两个真实后果（用户 2026-10-24 报障，同一根因）：
             ① **「豆包视频已经生成完毕，刷新过后视频依旧丢失」**：
                任务本身是 done、`file_id` 也有、文件也在磁盘上，
                但节点永远不回填 → 退出画布再进来就是空节点；
             ② **「退出去后点进来，生成中卡片直接丢失」**：
                历史里有旧 failed → 正在生成的**新**任务被误判成已结束
                → 一进画布就退出生成态。 */
        const latest = r.tasks.find((x: { source_node_id: string }) => x.source_node_id === id)
        const st = String((latest as { status?: string } | undefined)?.status || '')
        /* ① 还在跑 → 恢复「生成中」浮层（刷新 / 重新进画布都能接上） */
        if ((st === 'running' || st === 'queued') && !runningTaskRef.current) {
          runningTaskRef.current = true
          setTaskRunning(true)
          setSubmitting(false)
          setTaskId(String(latest.id || ''))
          const ts = latest.created_at ? Date.parse(latest.created_at) : NaN
          setGenStart(Number.isFinite(ts) ? ts : Date.now())
          /* ⚠️⚠️ **必须同时恢复 `vidRunStart`**（用户 2026-11-12：
             「生成视频中返回主界面重新点开后会重新加载进度」）。
             进度条是 `useGenPct(vidRunStart, vidEstimate)` 算的，而这里原来只设了
             旧的 `genStart` → `vidRunStart` 一直是 0 → 重新进画布时进度**从 0% 重跑**，
             哪怕任务其实已经跑了三分钟。
             ✅ 用任务的 `created_at` 当基准 → 接回来就是真实进度。 */
          setVidRunStart(Number.isFinite(ts) ? ts : Date.now())
        }
        /* ② **最新任务**失败/取消 → 退出生成态并给出原因。
              ⚠️ 这里**不再 return**：轮询要继续跑下去。
                 旧代码 return 会让轮询永久停摆 ——
                 之后「重新生成」「在别的标签页里生成」这类情况，
                 这个节点就再也接不上了（只靠刷新才能恢复）。 */
        if (st === 'failed' || st === 'cancelled') {
          runningTaskRef.current = false
          setSubmitting(false)
          setTaskRunning(false)
          setTaskId('')
          setGenStart(0)
          setVidRunStart(0)   // 失败 → 进度起点归零
          const msg = String((latest as { error?: string }).error || '')
          if (msg) setErr(msg)
        }
        /* ③ **最新任务**完成且有文件 → 回填节点（这是「重新打开画布还能看到视频」的唯一途径） */
        const t = (st === 'done' && (latest as { file_id?: string })?.file_id)
          ? latest as { file_id?: string; updated_at?: string; finished_at?: string }
          : null
        if (t && t.file_id) {
          const currentMeta = metaRef.current
          const genTime = t.updated_at || t.finished_at || ''
          const changedFile = t.file_id !== fileId
          const changedTime = (currentMeta.genTime || '') !== genTime
          runningTaskRef.current = false     // 出片了 → 退出生成态（浮层随之收起）
          if (changedFile || changedTime) {
            /* ⚠️ 只在**真的要写回**时才记「模型用过」——
               轮询是每 3s 一轮且不再停，放外面会反复写 localStorage。 */
            markModelUsed(model)
            const patch: Record<string, unknown> = {
              meta: {
                ...currentMeta,
                genTime,
                // 显示实际使用的模型（对齐用户要求：不再写“去水印”）
                generated_by: `豆包 ${videoModelLabel(model)}`,
              },
            }
            if (changedFile) {
              setFileId(t.file_id)
              setTaskRunning(false)
              // ⚠️ 提示里不要带模型名（用户要求「生成成功后不要显示模型名」）：
              // 那句会挂在节点上方 2.6s，而 TaskBadge 恰好此时才消失，
              // 两者叠在一起看着像「还没生成完」。要说清发生了什么、别加噪音。
              /* ⚠️ 用户 2026-10-21：生成成功后节点下方不再显示那行小字，
                 成功记录只进「实时日志」（hub 侧已有「生成完成」日志）。 */
              patch.fileId = t.file_id
              // ⚠️ **必须按所选比例写死节点宽高**（用户实测：视频生成了、节点却留一大块空白）。
              // 原来这里只写 fileId，width/height 都不写：
              //   · AI 生成路径下节点常常只有 `width`、`height` 是 None
              //     → 下面 `nodeRatio = d.width / d.height` = NaN
              //     → `sizedByRatio` 恒为 false → 回退「按视频原始比例」分支，
              //       而高度缺失 → 卡片按 min-height 撑出一个大空盒子。
              // 做法与图片节点的 `applyGenerated` 一致：按 genRatio 算宽高并置 sizedByRatio。
              {
                const [rw, rh] = String(currentMeta.genRatio || ratio || '16:9')
                  .split(':').map(Number)
                if (rw && rh) {
                  const prevW = (d.width as number) || 580
                  const prevH = (d.height as number) || 326
                  // 高度维持原样、宽度按比例算，夹在 260~760（免得 9:16 拉出几千像素宽）
                  const nw = Math.round(Math.min(760, Math.max(260, prevH * (rw / rh))))
                  const nh = Math.round(nw * (rh / rw))
                  patch.width = nw
                  patch.height = nh
                  const nm = patch.meta as Record<string, unknown>
                  nm.sizedByRatio = true
                  rf.setNodes((nds: any[]) => nds.map((n) => (
                    n.id === id ? { ...n, data: { ...n.data, width: nw, height: nh } } : n
                  )))
                }
              }
              // 对齐 LibTV：生成完成后标题显示文件名（从素材库反查 name，找不到就保持「视频节点 N」）
              fetch('/api/files').then((r) => r.json()).then((res) => {
                const f = (res.files || []).find((x: any) => x.id === t.file_id)
                if (f?.name) {
                  window.dispatchEvent(new CustomEvent('node:update', {
                    detail: { id, patch: { title: f.name } },
                  }))
                }
              }).catch(() => {})
            }
            window.dispatchEvent(new CustomEvent('node:update', { detail: { id, patch } }))
          }
        }
      } catch { /* ignore */ }
      if (!stop) setTimeout(tick, 3000)
    }
    tick()
    return () => { stop = true }
  }, [id, fileId])


  /* ⚠️ 函数级重入锁（理由同图片节点：不依赖按钮 disabled） */
  const genLockRef = useRef(false)

  const generate = async () => {
    if (genLockRef.current) return
    genLockRef.current = true
    // 找上游：文本节点提供提示词、图片节点提供参考图（使用画布实时连线，不依赖后端保存）
    // 注意：refIds 顺序必须和 @图片N 的编号顺序一致，确保选中的图片就是指定参考图
    /* 提示词 = 上游文本节点 + 自己写的（与图片节点同一口径），但**绝不能重复**。

       ⚠️ 踩过的两个坑，别改回去：
       1. 原来是**二选一** `上游 ? 上游 : 自己写` —— 只要连线还在，
          用户自己补的那几句就被静默丢掉（写了等于没写）。
       2. 改成 `[...上游, 自己写]` 后又重复了：输入框本来就被**自动填入了上游内容**
          （见上面的 autoFilled effect），用户只改一个字，`own` 里就已经含着上游全文
          → 再拼一次 = 同一段提示词发两遍（用户实测报的）。

       判据：**输入框里是否已经包含了全部上游内容**。
         · 含 → 只用输入框（自动带入未改 / 改了几个字，都不会重复）
         · 不含（用户全删重写了）→ 上游 + 自己写的，两段都在
    */
    const upstreamParts = connectedTexts
      .map((n) => ((n.data.content as string) || '').trim())
      .filter(Boolean)
    const own = prompt.trim()
    const ownCoversUpstream = upstreamParts.length > 0
      && upstreamParts.every((u) => own.includes(u))
    const textParts = ownCoversUpstream ? [own] : [...upstreamParts, own].filter(Boolean)
    const refIds = allRefIds
    let finalPrompt = textParts.join('\n\n').trim()
    // 有参考图时自动加上 @图片N 引用，让豆包知道这些图是给视频用的参考图
    if (refIds.length > 0 && !/@(?:图|图片)\d/.test(finalPrompt)) {
      const refMentions = refIds.map((_, i) => `@图片${i + 1}`).join(' ')
      finalPrompt = `${refMentions}\n${finalPrompt}`
    }
    if (!finalPrompt) {
      genLockRef.current = false
      setErr('请先填写提示词，或连接一个文本节点作为提示词')
      return
    }
    // 编辑框里显示的是 @图片1（图片名称），发送给豆包前去掉名称部分
    const cleanPrompt = finalPrompt
      .replace(/@(图片|图)(\d+)（[^）]*）/g, '@$1$2')
      .replace(/@(图片|图)(\d+)\([^)]*\)/g, '@$1$2')
    // 根据用户勾选的“生成前处理”选项做替换/精简
    let sendPrompt = cleanPrompt
    let sendRefIds = refIds
    if (cleanNames) sendPrompt = replaceNames(sendPrompt)
    if (cleanBrands) sendPrompt = removeBrandsAndPlaces(sendPrompt)
    if (dropRefs) {
      sendRefIds = []
      sendPrompt = removeRefMentions(sendPrompt)
    }
    if (shorten) sendPrompt = shortenPrompt(sendPrompt)
    if (!sendPrompt) {
      genLockRef.current = false
      setErr('处理后提示词为空，请调整选项或填写提示词')
      return
    }
    // 逐张参考图的角色，与 sendRefIds **严格同序同长**。
    // 上游连线来的参考图没有角色概念 → 「参考图」（hub 会跳过这个值，不额外拼句子）；
    // 面板里手动加的按角色标签走。hub 侧拼成「第N张参考图作为{角色}参考」，
    // 所以这里给的是**光杆名词**（人物/背景/音频），别再加「参考」二字。
    const sendRefRoles = sendRefIds.map((fid) => {
      /* ⚠️⚠️ **首尾帧预设生成的图片 → 角色必须是「首帧 / 尾帧」**
         （用户 2026-10-22：「传输给生成视频的模型的时候也要标明首帧尾帧」）。
         后端（`backend/hub/runner.py` 的 `_generate`）会把非「参考图」的角色
         拼成「第N张参考图作为{角色}参考」→ 最终「…作为首帧参考」，
         模型才知道哪张约束开头、哪张约束结尾。
         `frameRole` 由 applyFramePreset 写进图片节点的 `data.meta`。 */
      const up = connectedImages.find((im) => im.data.fileId === fid)
      const frameRole = (up?.data?.meta as { frameRole?: 'first' | 'last' } | undefined)?.frameRole
      if (frameRole === 'first') return '首帧'
      if (frameRole === 'last') return '尾帧'
      if (upstreamIds.includes(fid)) return '参考图'
      const key = refItems.find((r) => r.id === fid)?.role
      return REF_ROLES.find((r) => r.key === key)?.label || '参考图'
    })
    setBusy(true); setErr(''); setGenStart(Date.now())
    // ⚠️ 立刻进入「生成中」态，不等 POST 返回、不等轮询（用户实测反馈「点了没反应」）
    setSubmitting(true)
    // 进度起点归零：这次提交要先显示「等待中」，等豆包真的开跑才重新计时
    setVidRunStart(0)
    /* 提交状态在 try/catch 里都要用 → 声明在 try 外 */
    let metaNow: Record<string, unknown> = {}
    try {
      /* 幂等键 + 提交状态写进**节点 meta**（随画布保存 → 刷新不丢）。
         上次结果未知时复用同一个 op id，后端按 client_op_id 去重，不会重复生成。 */
      const curMeta = ((rf.getNode(id)?.data?.meta ?? {}) as Record<string, unknown>)
      const { opId, reused } = resolveClientOperation(id, 'v', curMeta)
      metaNow = writeSubmitMeta(id, curMeta, {
        [SUBMIT_META.opId]: opId,
        [SUBMIT_META.state]: 'submitting',
        [SUBMIT_META.stage]: reused
          ? '正在提交生成任务（沿用上次未确认的提交）'
          : SUBMIT_STAGE_TEXT.submitting,
      })
      const r: any = await api.post('/api/generate/video', {
        canvas_id: (window.location.hash.match(/#\/c\/([a-z0-9]+)/) || [])[1],
        source_node_id: id, provider, prompt: sendPrompt,
        duration, ratio, model, ref_file_ids: sendRefIds, ref_roles: sendRefRoles,
        // ⚠️ 胶囊上选中的参数**全部**下发。以前只发 duration/ratio/model，
        // 清晰度/音频/数量选了等于没生效（后端连字段都没有）——
        // 用户实测反馈：「胶囊选中的参数是多少，传给豆包的参数就多少」。
        clarity: vidClarity, audio: vidAudio, count: vidCount,
        // 幂等键从节点 meta 来：刷新后仍然有效，重试不会变成第二个任务
        client_op_id: opId,
        /* force=1：**用户手动点「生成」就是明确意图**，不能被后端那条
           「同节点+同提示词+同参数、10 分钟内」的内容级去重静默吞掉
           （否则用户「重新生成同一句提示词」会拿到上一次的旧任务，
            甚至拿到一条 failed 的旧任务，看起来像「点了没反应」）。
           内容级去重是给**不带 op id 的脚本**防连发用的，UI 不该被它拦。 */
        force: true,
      })
      // 视频是异步任务：提交后豆包还在后台生成，进度条要一直显示到真正完成
      // 已受理 → 清掉 op id（下次点击才是新任务），留下 accepted 标记
      metaNow = writeSubmitMeta(id, metaNow, {
        [SUBMIT_META.opId]: undefined,
        [SUBMIT_META.state]: 'accepted',
        [SUBMIT_META.stage]: undefined,
      })
      setSubmitting(false)
      setTaskRunning(true)
      setTaskId(String((r as any)?.task_id || ''))
      setGenOpen(false)
    } catch (e) {
      // 提交失败：要退出「生成中」态，否则进度条会一直转
      setSubmitting(false)
      const raw = String((e as Error).message || e)
      if (submissionAcceptanceUnknown(e)) {
        /* 结果未知（断网 / 408 / 5xx）：**保留 op id** →
           用户再点一次会复用同一个提交，后端返回原任务，不会重复生成/扣费。 */
        writeSubmitMeta(id, metaNow, {
          [SUBMIT_META.state]: 'unknown',
          [SUBMIT_META.stage]: SUBMIT_STAGE_TEXT.unknown,
        })
        setErr(`${raw} · ${UNKNOWN_HINT}`)
      } else {
        // 明确被拒（4xx / 409 冲突）→ 清掉 op id，下次以全新提交重来
        writeSubmitMeta(id, metaNow, {
          [SUBMIT_META.opId]: undefined,
          [SUBMIT_META.state]: 'rejected',
          [SUBMIT_META.stage]: undefined,
        })
        setErr(raw)
      }
    } finally { genLockRef.current = false; setBusy(false) }
  }

  /* 空节点（还没生成视频）没有素材撑高度 —— 不指定比例的话高度由内容决定，
     看起来就是一张扁卡（用户截图：「原始比例 16:9，显示效果异常」）。
     比例必须作用在**卡片根元素**上：作用在内部容器会再叠加卡片 padding，
     量出来是 1.727 而不是 1.779（实测过）。已经调过尺寸（d.height）时尊重用户。 */
  const emptyAspect = /^\d+:\d+$/.test(ratio) ? ratio.replace(':', ' / ') : '16 / 9'
  const emptySize = !fileId && !d.height ? { aspectRatio: emptyAspect } : {}

  /* ── 内联播放器的几个小动作（见文件顶部 VideoNode 的状态注释）────────── */
  const fmtVidTime = (s: number) => {
    if (!isFinite(s) || s < 0) s = 0
    const m = Math.floor(s / 60)
    const ss = Math.floor(s % 60)
    return `${String(m).padStart(2, '0')}:${String(ss).padStart(2, '0')}`
  }
  /** 移入卡片：自动播放。
   *  ⚠️ 带声音的 `play()` 会被浏览器自动播放策略拒绝（悬停不算用户手势）→
   *  退回静音重试，并把音量键切成静音态，保证「靠上去一定会动」。 */
  const playOnHover = () => {
    const v = videoRef.current
    if (!v) return
    v.muted = vMuted
    const p = v.play()
    if (p && typeof p.catch === 'function') {
      p.catch(() => {
        v.muted = true
        setVMuted(true)
        void v.play().catch(() => { /* 连静音都被拒（极少），等用户点一下播放键 */ })
      })
    }
  }
  /** 真的停下来并回到起点（时间 + **画面**都要回第一帧）。 */
  const hardStop = () => {
    const v = videoRef.current
    if (!v) return
    v.pause()
    try { v.currentTime = 0 } catch { /* 元数据还没到，忽略 */ }
    setVPlaying(false)
    setVTime(0)
    /* ⚠️ 单独设 currentTime 有时只改了时间轴、**画面不重绘**（Chromium 在
       paused + 未 seek 完成时的常见现象）→ 用户看到的就是「停在上一帧」。
       下面两招兜底：
         ① seeked 事件到了再 pause 一次（逼解码器出首帧）
         ② 下一帧如果还没归零就再设一次（seek 偶尔被丢掉） */
    const rePause = () => { try { v.pause() } catch { /* ignore */ } }
    v.addEventListener('seeked', rePause, { once: true })
    requestAnimationFrame(() => {
      try { if (v.currentTime > 0.05) v.currentTime = 0 } catch { /* ignore */ }
    })
  }
  /** 鼠标移出：**锁定时不打断**（点击播放后鼠标移开要继续播）。
   *  锁没上就照旧结束（用户原有的「移开就停」）。 */
  const stopOnLeave = () => {
    if (vLockedRef.current) return
    hardStop()
  }
  /** 点击视频：锁定播放 / 解除锁定。
   *  · 暂停中 → 锁住 + 播
   *  · 悬停正在播（没锁）→ 只上锁（用户想接着看）
   *  · 已锁 → 停 + 解锁（再点一下就是"我不想看了"） */
  const onClickVideo = () => {
    const v = videoRef.current
    if (!v) return
    if (v.paused) {
      vLockedRef.current = true; setVLocked(true)
      v.muted = vMuted
      void v.play().catch(() => { v.muted = true; setVMuted(true); void v.play().catch(() => {}) })
    } else if (!vLockedRef.current) {
      vLockedRef.current = true; setVLocked(true)
    } else {
      vLockedRef.current = false; setVLocked(false)
      hardStop()
    }
  }
  /* 点到自己这块以外 → 结束播放（用户 2026-11-12：「电脑其他空白处地方结束播放」）。
     ⚠️ 判断用**自己的容器**（`.node-media-vid`），不能用全局类名：
        画布上有多个视频节点，用类名的话点 B 视频会把 A 也算成"点在视频上" → A 停不下来。
     ⚠️ 捕获阶段 + document：点画布空白、别的节点、侧栏都要能收到。 */
  useEffect(() => {
    /* ⚠️⚠️ **常驻监听、且无条件归零**（用户 2026-11-12 两次反馈
       「点击空白处视频停在上一帧而不是回到原点」）。
       之前写成 `if (!vPlaying && !vLocked) return` —— 依赖播放状态注册监听，
       于是这些情况全都漏了、点空白毫无反应：
         · 悬停播到一半**自己播完**（vPlaying 已变 false，但画面停在最后一帧）
         · 中途被暂停过（paused=true，但 currentTime 不在 0）
         · 任何异常状态把 vPlaying 弄成 false
       ✅ 现在：只要**不在原点**，点外面就归零；已经在原点就什么都不做（省开销）。 */
    const onDown = (e: PointerEvent) => {
      const v = videoRef.current
      if (!v) return
      const t = e.target as HTMLElement | null
      const mine = v.closest('.node-media-vid')
      if (mine && t && mine.contains(t)) return      // 点自己：交给 onClick
      if (v.paused && v.currentTime <= 0.05) return  // 本来就在第一帧
      vLockedRef.current = false; setVLocked(false)
      hardStop()
    }
    document.addEventListener('pointerdown', onDown, true)
    return () => document.removeEventListener('pointerdown', onDown, true)
  }, [])
  const togglePlay = () => {
    const v = videoRef.current
    if (!v) return
    if (v.paused) {
      /* 点播放钮 = 明确的"我要看"意图 → 同样上锁，否则鼠标一移开就被
         `stopOnLeave` 停掉（用户 2026-11-12 要的是"点击后可以继续播放"）。 */
      vLockedRef.current = true; setVLocked(true)
      void v.play().catch(() => {})
    } else {
      v.pause()
    }
  }
  const seekTo = (t: number) => {
    const v = videoRef.current
    if (v) v.currentTime = t
    setVTime(t)
  }
  const setVolume = (val: number) => {
    const v = videoRef.current
    if (v) { v.volume = val; v.muted = val === 0 }
    setVVol(val)
    setVMuted(val === 0)
  }
  const toggleMute = () => {
    const v = videoRef.current
    if (!v) return
    const next = !vMuted
    v.muted = next
    if (!next && v.volume === 0) { v.volume = 0.6; setVVol(0.6) }
    setVMuted(next)
  }

  return (
    /* ⚠️ 有视频时**不设 minHeight**（用户实测：视频按 16:9 贴合了、卡片下方却留一块空白）。
       固定 `d.height || 320` 会把卡片撑到 320，而 500 宽的视频只有 281 高 → 多出 ~40px 空白。
       卡片高度交给 `.node-body.has-media{flex:0 0 auto}` 紧贴视频；
       没有 height 时（AI 生成路径可能只写 width）也让内容自己决定高度。 */
    <div className="canvas-node relative"
         style={{ width: d.width || 580, ...(d.height ? { minHeight: d.height } : {}),
                  ...emptySize, ...(vidIntroStyle || {}) }}
         /* ⚠️⚠️ **双击节点空白处 → 聚焦并居中**（用户 2026-10-22：
            「双击节点聚焦后应该居中显示」）。
            ⚠️ 双击**媒体/按钮/输入框/标题栏**时不触发 —— 它们各有自己的行为。 */ onDoubleClick={(e) => {
           if ((e.target as HTMLElement).closest('video, img, button, input, textarea, .node-title, .img-toolbar')) return
           e.stopPropagation()
           window.dispatchEvent(new CustomEvent('canvas:focus-node', { detail: { id } }))
         }}>
      {/* 默认端口（无 id）：老连线挂它上面，不能删 */}
      <PortHandle nodeId={id} type="target" />
      {/* 视频节点功能条（LibTV 风格）：**有视频了**并且选中时才显示。
          空节点（只有相机占位图）显示这一排「首帧控制/多角度/打光/高清/元素编辑/图层分离」
          没有意义 —— 它是对已有视频做后处理的入口；空节点该看到的是输入框。 */}
      {selected && !!fileId && (
        <div className="img-toolbar nodrag nowheel" onDoubleClick={(e) => e.stopPropagation()}>
          <button className="itb" title="首帧控制（即将上线）"
                  onClick={(e) => { e.stopPropagation(); notReady('首帧控制') }}>
            <Play size={12.5} /> 首帧控制 <ChevronDown size={11} className="opacity-55" />
          </button>
          <span className="itb-sep" />
          <button className="itb" title="多角度（即将上线）"
                  onClick={(e) => { e.stopPropagation(); notReady('多角度') }}>
            <Hexagon size={12.5} /> 多角度
          </button>
          <button className="itb" title="打光（即将上线）"
                  onClick={(e) => { e.stopPropagation(); notReady('打光') }}>
            <Sun size={12.5} /> 打光
          </button>
          <button className="itb" title="高清（即将上线）"
                  onClick={(e) => { e.stopPropagation(); notReady('高清') }}>
            <SquareDashed size={12.5} className="hd-icon" /> 高清 <ChevronDown size={11} className="opacity-55" />
          </button>
          <span className="itb-sep" />
          <button className="itb" title="元素编辑（即将上线）"
                  onClick={(e) => { e.stopPropagation(); notReady('元素编辑') }}>
            <RefreshCw size={12.5} /> 元素编辑
          </button>
          <button className="itb" title="图层分离（即将上线）"
                  onClick={(e) => { e.stopPropagation(); notReady('图层分离') }}>
            <Layers size={12.5} /> 图层分离
          </button>
          <span className="ml-auto flex items-center gap-0.5">
            <button className="itb-icon" title="画笔（即将上线）"
                    onClick={(e) => { e.stopPropagation(); notReady('画笔') }}><Pencil size={13} /></button>
            <button className="itb-icon" title="平移（即将上线）"
                    onClick={(e) => { e.stopPropagation(); notReady('平移') }}><Move size={13} /></button>
            <button className="itb-icon" title="全屏查看"
                    onClick={(e) => { e.stopPropagation(); setVidFull(true) }}><Maximize2 size={13} /></button>
          </span>
        </div>
      )}
      {/* ⚠️ 「生成中」不再用卡片上方那条文字进度（用户 2026-10-17 要求
          **一比一还原图片节点**：卡片正中一个胶囊「⏳ 生成中 8%」）。
          那条进度删掉，改在 `.node-body` 末尾挂 GenOverlay（见下方）。
          取消入口跟着挪进胶囊里（悬停才出现，静止时与截图一致）。 */}
      {/* 标题在功能条下方（对齐 LibTV）。
          ⚠️ 右上角那颗「生成视频」按钮已删除（用户要求）。它同时是**有视频的节点
          唯一打开输入框的入口**（空节点那边还有「首帧生成视频」按钮，不受影响），
          所以改成**双击标题栏**打开 composer，能力不丢。 */}
      {/* ⚠️ 标题双击 = **重命名**（用户 2026-10-25：「将双击标题打开生成面板去掉，
          直接改成重命名」）。原来这里双击是开关生成面板，和改名抢同一个手势。 */}
      <div className="node-title">
        {fileId ? <Play size={12} className="shrink-0" /> : <Film size={12} className="shrink-0" />}
        <EditableNodeTitle id={id} title={d.title}
                           fallback={<>视频节点 {typeIdx}</>} />
        <span className="node-title-dim ml-auto whitespace-nowrap">
          {vidDim ? `${vidDim.w} × ${vidDim.h}` : ''}
        </span>
      </div>
      {/* has-media：有视频时让正文区紧贴媒体，避免视频下方留一条空白
          （配 `.node-body.has-media{flex:0 0 auto}`） */}
      <div className={`node-body${fileId ? ' has-media' : ''}`}>
        {fileId ? (
          <div className="node-media node-media-vid group relative"
               /* 用户 2026-11-12：「存在数据的视频节点点击后还可以继续播放，
                  电脑其他空白处地方结束播放」，并且明确「**是在悬停就播、移开就停的基础上加上的**」。
                  → 三层行为：
                    ① 悬停 → 播放；移出 → 停（**原有行为，保留**）
                    ② 点击 → **锁定播放**：移开鼠标也继续播
                    ③ 点空白处 → 结束播放（解锁 + 回起点） */
               onPointerEnter={playOnHover}
               onPointerLeave={stopOnLeave}
               /* ⚠️ **不要 stopPropagation**（用户 2026-11-12：「点击后周围的 border 呢」）：
                  视频区域在节点内部，把 click 拦住 → React Flow 收不到 → 节点不会被选中
                  → 选中态的白色光晕/虚线框全都没了。
                  点节点内部本来就不会被当成「点画布空白」，所以放行是安全的。 */
               onClick={() => onClickVideo()}>
            <video ref={videoRef} src={fileRaw(fileId)}
                   /* ⚠️ **不要 controls**：浏览器原生控件会带出画中画 / 投屏两个图标
                      （用户截图点名要禁掉）。下面两个 attribute 是二次兜底。 */
                   disablePictureInPicture
                   disableRemotePlayback
                   playsInline
                   preload="metadata"
                   className="block w-full object-contain"
                   style={sizedByRatio
                     ? { aspectRatio: ratio.replace(':', ' / ') }
                     : vidDim ? { aspectRatio: `${vidDim.w} / ${vidDim.h}` } : undefined}
                   onTimeUpdate={(e) => setVTime(e.currentTarget.currentTime)}
                   onPlay={() => setVPlaying(true)}
                   onPause={() => setVPlaying(false)}
                   /* ⚠️ 播完**必须回起点**（用户 2026-11-12：「点击空白处视频停留在
                      上一次播放到的地方而不是恢复原点」）。
                      漏了这行的话：视频自然播完 → `vPlaying=false` →
                      「点空白就停」的 effect 判断 `!vPlaying && !vLocked` 直接 return，
                      监听根本不再注册 → 停在最后一帧，怎么点空白都不回原点。 */
                   onEnded={() => { vLockedRef.current = false; setVLocked(false); hardStop() }}
                   onClick={(e) => { e.stopPropagation(); togglePlay() }}
                   onLoadedMetadata={(e) => {
                     const w = e.currentTarget.videoWidth, h = e.currentTarget.videoHeight
                     setVidDim({ w, h })
                     setVDur(isFinite(e.currentTarget.duration) ? e.currentTarget.duration : 0)
                     if (!(w > 0 && h > 0)) return
                     /* 尺寸归一化：**所有视频节点统一成默认宽度 580 + 视频真实比例**。
                        ⚠️ 用户报的「同样 16:9，一个卡大一个卡小」就是这里造成的：
                        老逻辑只要 `d.width` 有值就 return，于是历史节点停留在 500 宽，
                        新节点是 580 宽 —— 参数一样、显示不一样。
                        `sizedByRatio`（按所选比例定过尺寸，如选了 4:3）时不动，
                        那是有意的比例选择，不能被视频原始比例覆盖。 */
                     if (sizedByRatio) return
                     const TARGET_W = 580            // = DEFAULT_SIZE.video.w，与新建节点一致
                     const targetH = Math.round(TARGET_W / (w / h))
                     if (Math.round((d.width as number) || 0) === TARGET_W
                         && Math.round((d.height as number) || 0) === targetH) return
                     rf.setNodes((nds: any[]) => nds.map((n) =>
                       n.id === id ? { ...n, data: { ...n.data,
                         width: TARGET_W, height: targetH } } : n))
                   }} />

            {/* 悬停控制条：**默认完全不可见**（opacity-0 + pointer-events-none），
                鼠标靠近卡片才淡入。四项：播放/暂停 · 当前/总时长 · 进度条 · 音量。
                nodrag/nowheel：拖进度条不能带动节点、滚音量不能缩放画布。 */}
            <div className="vid-hover-ui nodrag nowheel"
                 onPointerDown={(e) => e.stopPropagation()}
                 onDoubleClick={(e) => e.stopPropagation()}>
              <button type="button" className="vid-btn" title={vPlaying ? '暂停' : '播放'}
                      onClick={(e) => { e.stopPropagation(); togglePlay() }}>
                {vPlaying ? <Pause size={13} /> : <Play size={13} />}
              </button>
              <span className="vid-time">
                {fmtVidTime(vTime)}<span className="vid-time-total"> / {fmtVidTime(vDur)}</span>
              </span>
              <input
                className="nodrag nowheel vid-range flex-1" type="range" min={0} max={vDur || 0} step={0.05}
                value={Math.min(vTime, vDur || 0)}
                style={{ ['--p' as string]: `${vDur > 0 ? (Math.min(vTime, vDur) / vDur) * 100 : 0}%` } as any}
                onChange={(e) => { e.stopPropagation(); seekTo(Number(e.target.value)) }}
                onClick={(e) => e.stopPropagation()}
                title="进度"
              />
              <button type="button" className="vid-btn" title={vMuted ? '取消静音' : '静音'}
                      onClick={(e) => { e.stopPropagation(); toggleMute() }}>
                {vMuted || vVol === 0 ? <VolumeX size={13} /> : <Volume2 size={13} />}
              </button>
              <input
                className="nodrag nowheel vid-range vid-range-vol" type="range" min={0} max={1} step={0.01}
                value={vMuted ? 0 : vVol}
                style={{ ['--p' as string]: `${(vMuted ? 0 : vVol) * 100}%` } as any}
                onChange={(e) => { e.stopPropagation(); setVolume(Number(e.target.value)) }}
                onClick={(e) => e.stopPropagation()}
                title="音量"
              />
            </div>

            {/* ⚠️ 右上角那个「查看 / 调整生成参数」魔杖按钮**已删除**
               （用户 2026-10-18：「有数据的视频节点点击直接显示功能栏」）。
               原来要点它（而且要悬停才显形）才叫出功能栏 —— 多一步、还容易点不到。
               ✅ 现在点节点即显示功能栏，不需要这个入口。 */}
          </div>
        ) : vidBlocked && !vidShowGen ? (
          /* ⚠️⚠️ **失败时整个媒体区就是失败卡片**（用户 2026-10-23：
             「视频节点生成失败应该整个页面显示生成失败，而不是还要保留一个摄像头」）。
             原来这里是「空态摄像头」+ 卡片下方一条失败条 → 看着像普通空节点。 */
          /* ⚠️ `absolute inset-0` → **填满整个卡面**（用户 2026-10-23：
             「卡面没有填充满」—— 原来只用 flex 撑内容高度，下半截空着）。
             ⚠️⚠️ **`&& !vidShowGen`**：正在生成时（vidShowGen = submitting || taskRunning）
             背景要恢复成**摄像头空态卡片**（用户 2026-10-23 截图：生成中却还压着
             一张半透明的失败卡）→ 失败卡只在「已失败且没在跑」时显示。 */
          /* ⚠️ `!m-0`：`.node-media` 自带 `margin:-10px`（给普通媒体块抵消
             .node-body 的 padding 用的）；absolute inset-0 已经是相对 .canvas-node，
             再带这个负 margin 就会**超出卡面 20px**（用户 2026-10-23：卡面没填满）。 */
          <div className="node-media node-media-vid absolute inset-0 z-[1] !m-0
                      flex items-center justify-center bg-[var(--c-surface-2)] px-6 py-4">
            <VidBlockedCard reason={vidBlocked.reason} taskId={vidBlocked.taskId}
                            onEditPrompt={vidEditPrompt} />
          </div>
        ) : (
          <div className="node-empty items-stretch" title="生成视频（豆包 Seedance）">
            {/* 空态占位图标 = **摄像机**（Video）。
               ⚠️ 曾一度改成 ▶ 播放三角（对齐 LibTV 深色卡片里的实心三角），
                  但在本项目浅色卡片上那个大三角太素、也不像产品图标 —— 用户 2026-10-22 要求回滚。 */}
            <div className="mx-auto"><Video size={56} strokeWidth={2.5} /></div>
            {/* ⚠️⚠️ **有参考图时隐藏「尝试：」入口**（用户 2026-10-22 给了对比图：
                「视频节点存在参考图替换成这个样式」= 只剩居中的播放图标）。
                **照文本节点的做法**（那里是 `{upstreamMedia.length === 0 && ...}`）：
                参考缩略图已经在 composer 顶部显示了，卡片里再堆入口会杂乱。
                判据用 `allRefIds`（连线来的 + 手动加的，两者都算参考）。 */}
            {allRefIds.length === 0 && (
            <div className="w-full">
              {/* 引导页只有两条入口（用户 2026-10-20）：
                  「预设」改回「尝试」，并删掉「直接写描述」那条 */}
              <div className="try-title">尝试:</div>
              <button className="try-item" onClick={(e) => { e.stopPropagation(); applyFramePreset('first') }}>
                <ImageIcon size={14} className="shrink-0" /> 首帧生成视频
              </button>
              {/* ⚠️ 这个入口**始终可点、可重复创建**（用户 2026-10-22 明确：
                  「按钮能再点，不是不能继续创建」——
                  之前我加的「已有组就灰化/拦截」是理解反了，已回退）。
                  每点一次 = 一个新的「首尾帧生成视频」组（2 图 + 1 新视频节点）。 */}
              <button className="try-item" onClick={(e) => { e.stopPropagation(); applyFramePreset('firstlast') }}>
                <Images size={14} className="shrink-0" /> 首尾帧生成视频
              </button>
            </div>
            )}
          </div>
        )}
        {/* 生成中：与图片节点**同一个组件、同一位置** —— 卡片正中的胶囊
            「⏳ 生成中 N%」（用户要求一比一还原）。
            `submitting` 阶段文案是「正在提交」，不显示 0%（还没发出去，不假装在涨）。
            取消放在胶囊里、悬停才浮现，静止时和截图一致。 */}
        {/* ⚠️ 等确认时**不显示**生成遮罩（`needsConfirm`）：
           遮罩是 `inset-0` + `z-10` 的全屏层，会**盖住**下面那条
           「等你确认 + 打开豆包网页」的警示条 → 按钮点不到
           （实测 Playwright 报 "GenOverlay intercepts pointer events"）。
           而且此刻豆包根本没在生成 —— 遮罩上的「生成中 N%」是假的，
           转圈更会强化「正在跑」的错觉。 */}
        {/* ⚠️ 等确认时**保留**遮罩，但胶囊文案换成「等你确认」、
            并多一个「打开豆包网页端」按钮（用户 2026-10-18：
            按钮就放在「生成中…」后面，替换原来「取消」的位置）。
            之前那版是另起一条橙色横幅 + 关掉遮罩 —— 既撑高节点，
            又和 LibTV 的胶囊形态不一致。 */}
          {(() => { console.log('[DBG video]', JSON.stringify({vidBlocked: vidBlocked?.kind, showGen: vidShowGen, submitting, taskRunning, needs: vidNeedsConfirm})); return null })()}
        {vidShowGen && (
          <GenOverlay
            pct={submitting ? 0 : vidPct}
            /* ⚠️ 四段状态（用户 2026-10-23）：
               正在提交 → 等你确认（豆包要用户确认参数）→ **等待中**（已提交、
               豆包还没真正开跑）→ 生成中（豆包确认开跑，进度开始涨）。 */
            stage={submitting ? '正在提交'
              : vidNeedsConfirm ? '等你确认'
              : vidRunStart ? '生成中' : '等待中'}
            startAt={submitting ? 0 : (vidRunStart || genStart)}
            /* ⚠️⚠️ 显示条件（用户 2026-10-18 截图确认）：
               「生成中 N% 后面跟一个按钮；**确认开始生成视频后就隐藏**」。
               ✅ 判据 = 「豆包要确认」**或**「还没拿到会话 id 但任务在跑」
                  —— 后者覆盖「豆包已经受理、确认卡刚弹出来但轮询还没回报」那 1~2 秒，
                     此时按钮就该在（用户截图里就是这个瞬间）；
                     一旦 `vidNeedsConfirm` 变 false（用户已确认、豆包真开始生成），
                     **按钮自动消失**，只剩干净的进度条。
               ⚠️ 不能只判 `vidShowGen && vidHubTaskId`：那样按钮会一直挂到生成结束，
                  用户确认后它还杵在那（用户明确要求隐藏）。 */
            /* ⚠️ 什么时候给「确定生成」按钮（用户 2026-10-24）：
               · 豆包明确要确认（vidNeedsConfirm）→ 必须给；
               · 或者**还没开始生成**（vidRunStart=0）但已经有 hub 任务 id
                 → 豆包可能正在等确认，先把入口给上，点了没确认清单会明确报错。
               · 豆包已经在生成（vidRunStart 有值）→ 不给，免得误导。 */
            onConfirm={
              vidShowGen && vidHubTaskId && !vidConfirmed
                && (vidNeedsConfirm || !vidRunStart)
                ? () => openDoubaoConfirm()
                : undefined
            }
            confirmMsg={vidConfirmMsg}
            opening={vidOpening} />
        )}
      </div>
      {/* 底部「豆包 Seedance x.x」模型名小字已去掉（用户要求）：
          模型在下方 composer 的参数胶囊里已经显示，节点底部再挂一行灰字是重复信息，
          空节点还因此多出一条没内容的边线。 */}
      {/* ⚠️ 不传 onCancel（用户 2026-10-18 要求去掉「取消」）：
         后端那个 cancel 接口只改本地任务状态，豆包侧照旧生成、账号余量照扣，
         而界面上的进度条会消失 → 用户以为任务停了、实际还在烧额度，
         甚至会「取消 → 看不到结果 → 再提交一次」变成两次计费。
         这是误导性 UI，比没有更糟。详见 TaskBadge 里的注释。 */}
      <TaskBadge nodeId={id} hideRunning onBlocked={setVidBlocked}
                 /* 父组件当前持有的任务 id：查不到任务时据此决定要不要继续轮询 */
                 activeTaskId={taskId}
                 /* 豆包真的开始生成 → 从这一刻起算进度 */
                 onRunStart={markVidRunStart}
                 /* ⚠️ 用户 2026-10-21：豆包因版权/人脸拦截 → 卡片下方的
                    「返回编辑提示词」→ 把光标送回本节点的提示词输入框。
                    用 DOM 查（节点 id → composer 里的 textarea）：
                    MentionEditor 没有暴露 ref，DOM 查最省事也最稳。 */
                 onEditPrompt={vidEditPrompt}
                 onNeedsConfirm={(v, hubId, confirmed) => {
                   setVidNeedsConfirm(v)
                   setVidHubTaskId(hubId)
                   // 后端说「已确认」→ 按钮收起来（用户 2026-10-18）
                   setVidConfirmed(!!confirmed)
                   // 「等你确认」→ false 说明用户**已经确认**、豆包开始生成了
                   // → 记一笔，让「打开豆包网页端」按钮隐藏（用户 2026-10-18）
                   if (v) setVidConfirmed(false)
                   // 状态解除（用户已确认、任务继续）→ 清掉提示与反馈
                   if (!v) { setVidConfirmMsg(''); setVidOpening(false) }
                 }} />

      {/* 下方跟随式 composer（点击节点后显示：提示词 + 参考图 + 参数胶囊 + 发送；对齐 LibTV）。
          ⚠️ 弹层打开时要挂 `composer-noclip`（overflow:visible）：composer 平时是
          overflow:hidden（保证底部参数行永远可见），而三颗胶囊的弹层都是**向上**弹的，
          不放开就会被整块裁掉 —— 表现成「点了没反应」。
          图片节点早就是这么做的（`paramMenu || modelMenu ? ' composer-noclip' : ''`），
          视频节点这边一直漏了。只在弹层打开时放开，平时仍保持 hidden。

          **输入框与功能条此消彼长**（用户要求）：
            空视频节点  → 显示输入框（就是在这里打字生成）；
            有视频的节点 → **只显示功能条、隐藏输入框**（用户 2026-10-18：
                           点节点直接出功能栏，右上角那个「查看/调整生成参数」
                           魔杖按钮已删除）。 */}
      {/* ⚠️ promptExpanded 也要撑住 composer：放大浮层开着时不能因为
          「点浮层里的输入框」被取消选中而把整块 composer（含浮层）卸载掉。 */}
      {/* ⚠️⚠️ **有视频（fileId）时不显示下方这一整块**（用户 2026-10-18 最终口径：
          「下方的这个对话栏不需要，只需要保留上方的」）。
          下方这块 = 参考图缩略图 + 模型/模式/参数胶囊 + 发送键，
          有视频时它跟上方那排「首帧控制/多角度/打光…」**功能重复**，
          两套同时显示既挤占空间又让人不知道该用哪个。
          ✅ 有视频 → 只留**上方**那排工具条（`selected && !!fileId` 的 img-toolbar）。
          ✅ 无视频 → 选中即显示输入框 + 功能条（空节点唯一的输入入口）。
          ⚠️ 之前这里被改成 `selected`（有数据也显示）—— 那轮理解错了「功能栏」
             指哪一排：用户指的是**上方**的工具条，不是下方的 composer。
          ⚠️ 右上角那个「查看/调整生成参数」魔杖按钮**已删除**（上一轮按要求删的），
             有视频后要重新生成走上方工具条 / 下方按需再调。 */}
      {/* ⚠️ 失败时**不显示 composer**（用户 2026-10-23）：卡面里已经有那张
          三角形失败卡片（含原因 + 重新编写提示词），下面再挂一个对话框就是重复。
          只有点了「重新编写提示词」才把 composer 唤出来。 */}
      {(genOpen || promptExpanded || (!fileId && selected && !vidBlocked)) && (
        <div ref={pickAnchorRef}
             className={`node-composer nodrag nowheel${
               vidParamOpen || vidModeOpen || vidModelOpen || hoverRef || textHover || refPickOpen
                 ? ' composer-noclip' : ''
             }`} onDoubleClick={(e) => e.stopPropagation()}>
          {/* ⚠️⚠️ **输入区上方那排功能胶囊**（用户 2026-10-22 给了截图）：
              +参考 / 标记 / 特效 / 角色库 / 运镜，最右端是「放大」。
              视频节点原来缺这一排（文本/图片都有），这次补齐并统一把放大按钮放到行内右侧。
              「特效 / 角色库 / 运镜」暂未实装，点击走 flashToast 提示。 */}
          <div className="mb-2 flex items-center gap-1.5">
            <button className="cap-pill" title="添加参考图"
                    onClick={(e) => { e.stopPropagation(); setRefPickOpen((v) => !v) }}>
              <Plus size={12} /> 参考
            </button>
            {([
              { key: '标记', Icon: Tag },
              { key: '特效', Icon: Sparkle },
              { key: '角色库', Icon: UserRound },
              { key: '运镜', Icon: Clapperboard },
            ] as const).map(({ key, Icon }) => (
              <button key={key} className="cap-pill" title={`${key}（即将上线）`}
                      onClick={(e) => {
                        e.stopPropagation()
                        ;(window as unknown as { flashToast?: (m: string) => void })
                          .flashToast?.(`${key}（即将上线）`)
                      }}>
                <Icon size={12} /> {key}
              </button>
            ))}
            {/* ⚠️ 无视频时 = **放大编辑**（原来输入框右上角那个小按钮的功能，已删）；
                已有视频时 = 全屏查看。 */}
            <button className="composer-expand inline"
                    title={fileId ? '放大查看' : '放大编辑'}
                    onClick={(e) => {
                      e.stopPropagation()
                      if (fileId) setVidFull(true)
                      else setExpandSignal((n) => n + 1)
                    }}>
              <Maximize2 size={13} />
            </button>
          </div>
          {(allRefIds.length > 0 || connectedTexts.length > 0) && (
            /* 参考图缩略图：与图片节点同一套外观 —— 没有蓝色底块、没有标题行，
               就是一行紧凑缩略图；数量用右侧小字说明；
               鼠标停在缩略图上会在它上方弹出放大预览。 */
            <div className="ref-row" data-ref-rows ref={refRowRef}>
              <div className="ref-track">
                {allRefIds.map((fid, i) => {
                  /* ⚠️ **首帧/尾帧标注放在这里**（用户 2026-10-22：
                     「首帧尾帧应该备注在视频节点的略缩图，而不是图片节点，
                       图片节点已经有标题了」）。
                     只对「首尾帧预设」生成的参考图显示（要求 fromPreset + frameRole 同时成立），
                     以后手动设的 frameRole 不会误标。 */
                  const srcNode = connectedImages.find((im) => im.data.fileId === fid)
                  const srcMeta = (srcNode?.data?.meta || {}) as
                    { frameRole?: 'first' | 'last'; fromPreset?: boolean }
                  const roleLabel = srcMeta.fromPreset && srcMeta.frameRole
                    ? (srcMeta.frameRole === 'first' ? '首帧' : '尾帧')
                    : null
                  return (
                  <span key={fid} className="ref-chip" data-fid={fid}
                        data-dragging={vidDrag.dragId === fid || undefined}
                        title={`${i + 1}｜拖动可排序`}
                        onMouseEnter={(e) => setHoverRef({
                          fid, x: (e.currentTarget as HTMLElement).offsetLeft,
                        })}
                        onMouseLeave={() => setHoverRef(null)}
                        onPointerDown={vidDrag.onRowDown(fid)}
                        onPointerMove={vidDrag.onRowMove}
                        onPointerUp={vidDrag.onRowUp}
                        onPointerCancel={vidDrag.onRowUp}
                        onDoubleClick={(e) => {
                          e.stopPropagation()
                          const src = connectedImages.find((im) => im.data.fileId === fid)
                          if (src) window.dispatchEvent(
                            new CustomEvent('canvas:focus-node', { detail: { id: src.id } }))
                        }}>
                    <RefThumb fid={fid} alt={`参考图${i + 1}`} />
                    {roleLabel && (
                      <span className={`ref-role ref-role-${srcMeta.frameRole}`}>{roleLabel}</span>
                    )}
                    {/* ⚠️ 角标按钮（用户 2026-10-22）：右下角 @ 指定这个参考、
                        右上角 × 移除（连线来的=断连线，手动的=删素材）。 */}
                    <RefChipCornerBtns
                      onAt={() => appendPromptRef(fid)}
                      onDelete={() => {
                        /* ⚠️ 删除时清掉悬停预览，否则它会卡在原地（用户 2026-10-22） */
                        setHoverRef(null); setTextHover(null)
                        const src = connectedImages.find((im) => im.data.fileId === fid)
                        if (src) {
                          const e = rf.getEdges().find((x) => x.source === src.id && x.target === id)
                          if (e) window.dispatchEvent(new CustomEvent(CUT_EDGE_EVENT, { detail: { id: e.id } }))
                        } else {
                          removeExtraRef(fid)
                        }
                      }}
                      delTitle={connectedImages.some((im) => im.data.fileId === fid)
                        ? '断开与上游节点的连线' : '删除这个素材'} />
                  </span>
                  )
                })}
                {/* 连线上来的**文本节点**也放进参考栏（原来是一行「已读取 N 个文本节点」，
                    用户要求并进来做胶囊）：只显示文本图标，悬停弹出圆角正方形的内容预览。 */}
                {connectedTexts.map((t) => (
                  <span key={t.id} className="ref-chip ref-chip-text"
                        title={`文本：${(t.data as WorkbenchNodeData).title || '文本节点'}`}
                        onMouseEnter={(e) => setTextHover({
                          id: t.id, x: (e.currentTarget as HTMLElement).offsetLeft,
                        })}
                        onMouseLeave={() => setTextHover(null)}>
                    <FileText size={20} />
                    <RefChipCornerBtns
                      onAt={() => {
                        const ti = connectedTexts.findIndex((x) => x.id === t.id)
                        if (ti < 0) return
                        const token = `@文本${ti + 1}`
                        if (vidPrompt.current?.insertToken) vidPrompt.current.insertToken(token)
                        else setPrompt((prev) => appendTokenKeepingAt(prev, token))
                      }}
                      onDelete={() => {
                        /* ⚠️ 删除时清掉悬停预览（用户 2026-10-22） */
                        setTextHover(null); setHoverRef(null)
                        const e = rf.getEdges().find((x) => x.source === t.id && x.target === id)
                        if (e) window.dispatchEvent(new CustomEvent(CUT_EDGE_EVENT, { detail: { id: e.id } }))
                      }}
                      delTitle="断开与上游文本节点的连线" />
                  </span>
                ))}
              </div>
              {/* ⚠️ **删掉了「参考图 (N)」计数**（用户 2026-10-22：「所有节点对话框的
                 『参考图(1)』这个内容删除掉」→ 确认指的是缩略图行右端那行计数文字）。
                 只在**确实有文本参考**时显示「文本 (N)」。 */}
              {connectedTexts.length > 0 && (
                <span className="ref-hint">文本 ({connectedTexts.length})</span>
              )}
              {/* 预览挂 .ref-row 上（.ref-track 是滚动容器，会把预览裁掉） */}
              {hoverRef && (
                <span className={`ref-zoom${refZoomDir === 'down' ? ' ref-zoom-down' : ''}`}
                      style={{ left: Math.max(0, hoverRef.x - 4) }}>
                  <img src={fileRaw(hoverRef.fid)} alt="" draggable={false} />
                </span>
              )}
              {textHover && (
                <span className={`ref-zoom ref-zoom-text${refZoomDir === 'down' ? ' ref-zoom-down' : ''}`}
                      style={{ left: Math.max(0, textHover.x - 4) }}>
                  <span className="ref-text-box">
                    {String(connectedTexts.find((t) => t.id === textHover.id)?.data.content || '')
                      .slice(0, 800) || '（这个文本节点还没有内容）'}
                  </span>
                </span>
              )}
            </div>
          )}
          {/* LibTV「全能参考」面板：胶囊或打 @ 打开 */}
          {refPickOpen && refPickAnchor && (
            <RefPicker anchor={refPickAnchor} onClose={() => setRefPickOpen(false)}
                       refs={allRefIds} activeId=""
                       onInsert={(fid) => { appendPromptRef(fid, allRefIds); setRefPickOpen(false) }}
                       onRemove={removeExtraRef}
                       onReorder={moveExtraRef}
                       onPickAsset={addExtraRef}
                       texts={nodes.filter((n) => n.type === 'text')
                         .map((n) => ({ id: n.id, name: (n.data as WorkbenchNodeData).title || '文本节点' }))}
                       onUseText={(nodeId) => window.dispatchEvent(new CustomEvent('canvas:connect', {
                         detail: { fromId: nodeId, toId: id },
                       }))}
                       roleOf={(fid) => REF_ROLES.find((r) => r.key === roleOf(fid))?.label || '人物'}
                       onCycleRole={(fid) => {
                         const cur = roleOf(fid)
                         const i = REF_ROLES.findIndex((r) => r.key === cur)
                         setRole(fid, REF_ROLES[(i + 1) % REF_ROLES.length].key)
                       }} />
          )}
          {/* ⚠️ 有视频时**不显示输入框**（用户 2026-10-18）：
             「有数据的视频节点点击直接显示功能栏」—— 是**功能栏**（模式/参数/发送），
             不是那个大输入框。输入框是**空节点**的入口；有数据后要改内容
             走功能栏里的参数重新生成。
             ⚠️ 有数据时若仍显示输入框，节点会一下子长高一截、且两套入口并存，
                用户分不清该在哪打字。 */}
          {!fileId && <MentionEditor
            value={prompt}
            onChange={setPrompt}
            placeholder="描述你想要生成的画面内容，@ 引用素材…"
            rows={3}
            onMention={() => setRefPickOpen(true)}
            onMentionClose={() => setRefPickOpen(false)}
            handleRef={vidPrompt}
            onExpandChange={setPromptExpanded}
            expandSignal={expandSignal}
            closeSignal={closeSignal}
            /* ⚠️⚠️ **放大浮层底部那条参数栏**（1:1 复刻 LibTV 截图）：
               模型 / 模式 / | / 参数 / （右）工具图标 · 积分 · 发送。
               ⚠️ 浮层里的胶囊只显示当前值、不做弹层（弹层相对 composer 定位，
                  搬进全屏浮层会错位）—— 要改参数回节点里点。
               发送按钮是真的可用的（直接 generate()），与节点底栏一致。 */
            overlayBottom={<>
              {/* ⚠️⚠️ 这些胶囊**要真能用**（用户 2026-10-22：「放大后里面的功能用不了」）。
                  弹层是相对节点 composer 定位的，搬进全屏浮层会跑出屏幕，
                  所以做法是：**先收起浮层、再打开节点上的弹层** —— 点击有反馈、参数也能改。 */}
              <button className="composer-pill shrink-0" title="切换模型（会回到节点上展开）"
                      onClick={(e) => {
                        e.stopPropagation()
                        setCloseSignal((n) => n + 1)
                        setVidModelOpen(true); setVidModeOpen(false); setVidParamOpen(false)
                      }}>
                <ModelIcon name={model} /> {videoModelLabel(model, extModels)}
                <ChevronDown size={11} className="opacity-50" />
              </button>
              <button className="composer-pill shrink-0" title="切换生成模式（会回到节点上展开）"
                      onClick={(e) => {
                        e.stopPropagation()
                        setCloseSignal((n) => n + 1)
                        setVidModeOpen(true); setVidModelOpen(false); setVidParamOpen(false)
                      }}>
                {VID_MODES.find((m) => m.key === vidMode)?.label || '全能参考'}
                <ChevronDown size={11} className="opacity-50" />
              </button>
              <span className="foot-divider" />
              <button className="composer-pill shrink-0" title="调整参数（会回到节点上展开）"
                      onClick={(e) => {
                        e.stopPropagation()
                        setCloseSignal((n) => n + 1)
                        setVidParamOpen(true); setVidModelOpen(false); setVidModeOpen(false)
                      }}>
                {ratio} · {vidClarity} · {duration}s · {vidCount}个
                {vidAudio && <Volume2 size={11} />}
                <ChevronDown size={11} className="opacity-50" />
              </button>
              <span className="ml-auto" />
              <span className="pe-stat" title="提示词字数">{prompt.length} 字</span>
              <button className="pe-icon" title="分镜脚本（即将上线）"
                      onClick={() => (window as unknown as { flashToast?: (m: string) => void })
                        .flashToast?.('分镜脚本（即将上线）')}>
                <FileText size={15} />
              </button>
              <button className="pe-icon" title="文字样式（即将上线）"
                      onClick={() => (window as unknown as { flashToast?: (m: string) => void })
                        .flashToast?.('文字样式（即将上线）')}>
                <Languages size={15} />
              </button>
              <button className="pe-icon" title="设置（即将上线）"
                      onClick={() => (window as unknown as { flashToast?: (m: string) => void })
                        .flashToast?.('设置（即将上线）')}>
                <SlidersHorizontal size={15} />
              </button>
              <button className="composer-send ml-1" title="开始生成"
                      onClick={(e) => {
                        e.stopPropagation()
                        generate()
                        /* 发送后收起浮层：closeSignal 递增（MentionEditor 内部监听后关闭） */
                        setCloseSignal((n) => n + 1)
                      }}
                      disabled={busy}>
                {busy ? <Loader2 size={14} className="animate-spin" /> : '↑'}
              </button>
            </>}
            onUnbindToken={unbindRefToken}
            mentionOptions={connectedImages.map((img, i) => ({
              id: img.id,
              label: `图片${i + 1}`,
              name: img.data.title || '',
              thumb: fileRaw(img.data.fileId),
              color: ['#f59e0b', '#3b82f6', '#10b981', '#ef4444', '#8b5cf6', '#ec4899'][i % 6],
            }))}
          />}
          {showClean && (
            <div className="mt-1.5 space-y-1 rounded-md border border-[var(--c-warn-border)] bg-[var(--c-warn-bg)]/60 px-2 py-1.5">
              <div className="text-[10px] uppercase tracking-wider text-[var(--c-warn)]/80">
                生成前处理（勾选后点发送自动替换）
              </div>
              <label className="flex items-center gap-1.5 text-[11px] text-[var(--c-fg-2)]">
                <input type="checkbox" checked={cleanNames} onChange={(e) => setCleanNames(e.target.checked)} className="accent-[var(--c-accent)]" />
                真实人名 → 男主/女主
              </label>
              <label className="flex items-center gap-1.5 text-[11px] text-[var(--c-fg-2)]">
                <input type="checkbox" checked={cleanBrands} onChange={(e) => setCleanBrands(e.target.checked)} className="accent-[var(--c-accent)]" />
                去掉品牌词和地名
              </label>
              <label className="flex items-center gap-1.5 text-[11px] text-[var(--c-fg-2)]">
                <input type="checkbox" checked={dropRefs} onChange={(e) => setDropRefs(e.target.checked)} className="accent-[var(--c-accent)]" />
                去掉参考图（本次不传图）
              </label>
              <label className="flex items-center gap-1.5 text-[11px] text-[var(--c-fg-2)]">
                <input type="checkbox" checked={shorten} onChange={(e) => setShorten(e.target.checked)} className="accent-[var(--c-accent)]" />
                提示词拆短（约 200 字内）
              </label>
            </div>
          )}
          {/* 底部胶囊顺序 = 模型 → 生成模式 → 参数 → 发送（对齐 LibTV）。
              之前这里最左边挂着一个**不可点**的「豆包 Seedance」静态胶囊，
              而真正能选模型的模型胶囊被排到了最后 —— 同一个信息出现两次、
              顺序也反了，看起来就是「两套模型信息拼在一起」。
              现在与图片节点的 composer 用同一套顺序（模型在左、参数贴着发送键），
              LibTV 那边也是「左模型选择 + 右工具区」。 */}
          <div className="composer-foot flex-wrap">
            {/* 每颗胶囊都套一层 `relative`，弹层才**跟着自己那颗胶囊**展开。
                不套的话 absolute 的弹层会以 .node-composer 为定位基准，
                于是「点最右边的参数胶囊、面板却从 composer 最左边冒出来」——
                位置明显偏掉。图片节点一直就是这么套的，这里补齐。 */}
            {/* 1) 模型胶囊（LibTV 截图 3：图标 + 名称 + 耗时徽章）
                模型名文字已恢复（用户要求「恢复模型文字」）。 */}
            <div className="relative shrink-0">
            <button className="composer-pill vid-model-cap model-capsule cursor-pointer"
                    title="选择视频模型"
                    onClick={(e) => {
                      e.stopPropagation()
                      const next = !vidModelOpen
                      setVidModelOpen(next); setVidModeOpen(false); setVidParamOpen(false)
                    }}>
              <ModelIcon name={model} />
              {/* 外接模型同理：显示名字而不是 custom:<id>（原来甚至显示成空白） */}
              <span className="max-w-[132px] truncate">{videoModelLabel(model, extModels)}</span>
              <ChevronDown size={12} className={`opacity-60 ${vidModelOpen ? 'rotate-180' : ''}`} />
            </button>
            {vidModelOpen && (
              <VidModelList value={model}
                            onChange={(v) => { setModel(v); markModelUsed(v); vidPickedRef.current = true }}
                            onClose={() => setVidModelOpen(false)}
                            ext={extModels.filter((x) => x.kind === 'video')} />
            )}
            </div>
            {/* ⚠️ **独立的「全能参考」按钮已删除**（用户 2026-10-22：
                「你怎么做了两个全能参考」）。
                它是「打开参考面板」的快捷入口，而「全能参考」本身已经是
                **生成模式菜单里的一项**（点它就会打开面板）→ 底栏出现两个同名胶囊，重复。
                LibTV 底栏只有「模型 | 模式 | 参数 | 发送」四段，这里照做。
                打开参考面板的入口：模式菜单 → 全能参考 / 图片参考。 */}
            {/* 2) 生成模式胶囊（LibTV 截图 2） */}
            <div className="relative shrink-0">
            <button className="composer-pill vid-mode-cap shrink-0 cursor-pointer"
                    title="视频生成模式"
                    onClick={(e) => {
                      e.stopPropagation()
                      const next = !vidModeOpen
                      setVidModeOpen(next); setVidModelOpen(false); setVidParamOpen(false)
                    }}>
              <Film size={12} />
              {VID_MODES.find((m) => m.key === vidMode)?.label || '全能参考'}
              <ChevronDown size={12} className={`opacity-60 ${vidModeOpen ? 'rotate-180' : ''}`} />
            </button>
            {vidModeOpen && (
              <VidModeMenu mode={vidMode} setMode={setVidMode}
                           modeOk={vidModeOk}
                           onClose={() => setVidModeOpen(false)}
                           onAction={(act) => {
                             if (act === 'firstlast') applyFramePreset('firstlast')
                             else if (act === 'openRef') setRefPickOpen(true)
                           }} />
            )}
            </div>
            {/* 3) 参数摘要胶囊（LibTV 截图 1）：点了展开那套五组大面板。
                放在最右、紧挨发送键 —— 与图片节点一致。 */}
            <div className="relative shrink-0">
            <button className="composer-pill vid-sum shrink-0 cursor-pointer"
                    title="视频参数（比例 / 清晰度 / 时长 / 音频 / 数量）"
                    onClick={(e) => {
                      e.stopPropagation()
                      const next = !vidParamOpen
                      setVidParamOpen(next); setVidModelOpen(false); setVidModeOpen(false)
                    }}>
              <Square size={12} />
              {ratio} · {vidClarity} · {duration}s · {vidCount}个
              {vidAudio && <Volume2 size={12} />}
              <ChevronDown size={12} className={`opacity-60 ${vidParamOpen ? 'rotate-180' : ''}`} />
            </button>
            {vidParamOpen && (
              <VidParamPanel
                ratio={ratio} setRatio={pickRatio}
                clarity={vidClarity} setClarity={setVidClarity}
                duration={duration} setDuration={setDuration}
                withAudio={vidAudio} setWithAudio={setVidAudio}
                genCount={vidCount} setGenCount={setVidCount}
                maxDuration={30}   /* 用户要求统一 4-30 秒，不再按模型分档 */
                onClose={() => setVidParamOpen(false)}
              />
            )}
            </div>
            {/* 4) 生成按钮与胶囊同一行、右对齐 */}
            {/* ⚠️⚠️ **任务在跑时也要禁用**（用户 2026-10-23）：
               `busy` 只覆盖「POST 还没回来」那段；POST 一返回 finally 就把 busy 置 false
               → 按钮解禁，而后台还在生成 → 再点一次 = **第二个任务 = 再扣一次额度**。
               `vidShowGen = submitting || taskRunning` 才是「真的还在生成」。 */}
            <button className="composer-send ml-auto shrink-0" title="开始生成（豆包 Seedance）"
                    onClick={(e) => { e.stopPropagation(); generate() }}
                    disabled={busy || vidShowGen}>
              {busy || vidShowGen ? <Loader2 size={13} className="animate-spin" /> : '↑'}
            </button>
          </div>
          {err && <div className="rounded-md bg-[var(--c-danger-bg)] px-2 py-1 text-[11px] text-[var(--c-danger)] mt-1.5">{err}</div>}
          {/* 视频节点的进度**只在下面的 TaskBadge 里报一次**。
              原先这里还叠一个 GenOverlay（百分比+取消），与 TaskBadge 的
              「转圈+进度文案」在同一个节点上同时出现，属于重复反馈；
              取消按钮已挪到 TaskBadge（见上面的 onCancel）。 */}
          {okMsg && <div className="mt-1.5 rounded-md bg-[var(--c-info-bg)] px-2 py-1 text-[11px] text-[var(--c-accent-text)]">{okMsg}</div>}
        </div>
      )}
      <PortHandle nodeId={id} type="source" />

      {/* 视频全屏查看 */}
      {vidFull && fileId && createPortal(
        <div className="fs-mask" onMouseDown={(e) => { if (e.target === e.currentTarget) setVidFull(false) }}>
          <div className="fs-img-panel">
            <video src={fileRaw(fileId)} controls autoPlay
                   disablePictureInPicture disableRemotePlayback
                   className="max-h-[80vh] max-w-[88vw]" />
            <button className="fs-close-img" title="关闭"
                    onClick={() => setVidFull(false)}>✕</button>
            <span className="fs-img-cap">{d.title || '视频'}</span>
          </div>
        </div>,
        document.body,
      )}
    </div>
  )
}

/** 图片节点：上传 / 展示 / 文本连线生成图片（豆包 Seedream 5.0 Lite） */
export function ImageNode({ id, data, selected }: NodeProps) {
  const d = data as unknown as WorkbenchNodeData
  /* 节点创建时的 1:1 → 16:9 过渡（用户 2026-10-21） */
  const { introStyle: imgIntroStyle } = useIntroRatio(d, id)
  const edges = useEdges()
  const nodes = useNodes()
  const self = nodes.find((n) => n.id === id)
  const typeIdx = nodes.filter((n) => n.type === 'image')
    .findIndex((n) => n.id === id) + 1
  const rf = useReactFlow()

  // 外接生图模型：推荐时要和内置模型一起参与候选，否则推荐不到它们
  const [customImageModels, setCustomImageModels] = useState<{ id: string }[]>([])
  useEffect(() => {
    api.get('/api/custom-models')
      .then((r: any) => setCustomImageModels(
        (r.models || []).filter((m: any) => m.kind === 'image').map((m: any) => ({ id: m.id }))))
      .catch(() => setCustomImageModels([]))
  }, [])
  const inputRef = useRef<HTMLInputElement>(null)
  const [imgDim, setImgDim] = useState<{ w: number; h: number } | null>(null)  // 原图尺寸（标题栏右侧显示）

  /* 素材分类（人物 / 场景 / 道具）—— 决定「一键整理」时它排在哪一行。
     标题栏那颗小标签点一下循环切换，落库到 `data.imgRole`
     （`canvasLayout.imageGroupOf` 优先读它，没有才按提示词关键词猜）。 */
  const [imgRole, setImgRole] = useState<string>(
    () => String((d as unknown as Record<string, unknown>).imgRole || ''))
  const cycleImgRole = () => {
    const cycle = ['', 'person', 'scene', 'prop']
    const next = cycle[(cycle.indexOf(imgRole) + 1) % cycle.length]
    setImgRole(next)
    window.dispatchEvent(new CustomEvent('node:update', {
      detail: { id, patch: { imgRole: next } } }))
  }
  const IMG_ROLE_LABEL: Record<string, string> = { person: '人物', scene: '场景', prop: '道具' }
  /* 这个节点的尺寸是不是「用户选的比例」定出来的（AI 生成路径会写 meta.sizedByRatio=true）：
     是 → 图片按所选比例渲染，节点框架不动；
     否（上传 / 外部写入的图）→ 图片按**原图比例**渲染，并把节点贴合到图片尺寸。 */
  const sizedByRatio = !!(d.meta as Record<string, unknown> | undefined)?.sizedByRatio
  /* 图片框用的比例，CSS aspect-ratio 直接吃 "宽 / 高"。
     不做约分 —— 约成 9:16 之后 object-contain 又会差出几像素黑边。
     初值先取已存的 width/height（重载时直接用，不会先闪一下 16:9），
     图片 onLoad 后再用原图真实比例覆盖。 */
  const [fitRatio, setFitRatio] = useState(() => {
    if (sizedByRatio) return ''
    const w = d.width as number | null, h = d.height as number | null
    return w && h ? `${w} / ${h}` : ''
  })
  const [imgFs, setImgFs] = useState(false)   // 图片全屏查看
  const [gridMenu, setGridMenu] = useState(-1)  // 宫格切分子菜单；-1=收起
  const [angleOpen, setAngleOpen] = useState(false)  // 多角度 3D 面板
  /** 多角度确认：把机位参数转成中文描述，塞进提示词前缀（用户可直接改） */
  const applyAngle = (ap: { horizontalAngle: number; pitchAngle: number;
                            cameraDistance: number; wideAngle: boolean }) => {
    const h = ap.horizontalAngle, t = ap.pitchAngle
    const dir = h === 0 ? '正面' : h === 90 ? '右侧' : h === -90 || h === 270 ? '左侧'
      : h === 180 || h === -180 ? '背面' : h > 0 ? `右侧 ${h}°` : `左侧 ${-h}°`
    const pitch = t > 0 ? `俯视 ${t}°` : t < 0 ? `仰视 ${-t}°` : '平视'
    const dist = ap.cameraDistance <= 3 ? '近景' : ap.cameraDistance >= 7 ? '全景' : '中景'
    const txt = `机位：${dir}，${pitch}，${dist}${ap.wideAngle ? '，广角' : ''}`
    setPrompt((p) => (p.includes('机位：') ? p.replace(/机位：[^，]*，[^，]*，[^，\n]*/g, txt) : `${txt}\n${p}`))
    setAngleOpen(false)
    setOkMsg('角度已写入提示词')
    window.setTimeout(() => setOkMsg(''), 2000)
  }
  // 子菜单用 fixed 定位（功能条是 overflow-x:auto，absolute 会被裁），按按钮锚点算坐标
  const gridBtnRef = useRef<HTMLButtonElement | null>(null)
  const [gridAnchor, setGridAnchor] = useState<HTMLElement | null>(null)
  const gridPos = useMemo(() => {
    if (gridMenu < 0 || !gridAnchor) return { display: 'none' as const }
    const r = gridAnchor.getBoundingClientRect()
    return {
      position: 'fixed' as const,
      top: Math.min(r.bottom + 4, window.innerHeight - 150),
      left: Math.max(8, Math.min(r.left, window.innerWidth - 130)),
    }
  }, [gridMenu, gridAnchor, imgDim])

  /**
   * 宫格切分：把当前图按 n×n 网格切成 n² 张，作为**新节点**铺在原节点右侧
   * （对齐 BeefTV「切分后的子图按网格排开」）。
   * 纯浏览器端 Canvas 裁切，不走后端 —— 切完直接上传成 fileId。
   */
  const doGridSplit = async (n: number) => {
    setGridMenu(-1)
    if (!fileId) { setErr('当前节点还没有图片'); return }
    setBusy(true); setErr('')
    try {
      const blob = await (await fetch(fileRaw(fileId))).blob()
      const bmp = await createImageBitmap(blob)
      const cw = Math.floor(bmp.width / n)
      const ch = Math.floor(bmp.height / n)
      if (cw < 8 || ch < 8) throw new Error('图片太小，切分后每格不足 8 像素')
      const canvas = document.createElement('canvas')
      canvas.width = cw; canvas.height = ch
      const ctx = canvas.getContext('2d')!
      const cuts: { blob: Blob; col: number; row: number }[] = []
      for (let r = 0; r < n; r++) {
        for (let c = 0; c < n; c++) {
          ctx.clearRect(0, 0, cw, ch)
          ctx.drawImage(bmp, c * cw, r * ch, cw, ch, 0, 0, cw, ch)
          const piece = await new Promise<Blob | null>((res) => canvas.toBlob(res, 'image/png'))
          if (piece) cuts.push({ blob: piece, col: c, row: r })
        }
      }
      bmp.close?.()
      // 逐张上传，然后按网格排布到原节点右侧
      const GAP = 24
      const x = (d.width as number) || 580
      const y = (d.height as number) || 320
      const newNodes: any[] = []
      for (const cut of cuts) {
        const fd = new FormData()
        fd.append('file', cut.blob, `split_${cut.col}_${cut.row}.png`)
        fd.append('kind', 'image')
        const r = await fetch('/api/files', { method: 'POST', body: fd })
        if (!r.ok) throw new Error(`第 ${cut.row * n + cut.col + 1} 格上传失败`)
        const up = await r.json()
        const nid = `n${Date.now().toString(36)}${cut.col}${cut.row}${Math.random().toString(36).slice(2, 5)}`
        newNodes.push({
          id: nid,
          type: 'image',
          position: {
            x: Math.round((self?.position.x ?? 0) + x + GAP + cut.col * (cw + GAP)),
            y: Math.round((self?.position.y ?? 0) + cut.row * (ch + GAP)),
          },
          data: {
            title: `${name || 'image'}_${cut.row + 1}-${cut.col + 1}`,
            content: '', fileId: up.id, width: cw, height: ch,
            meta: { uploaded: true, splitFrom: fileId, grid: `${n}x${n}` },
          },
        })
      }
      if (newNodes.length) rf.setNodes((nds) => [...nds, ...newNodes])
      setOkMsg(`已切成 ${cuts.length} 张`)
      window.setTimeout(() => setOkMsg(''), 2400)
    } catch (e) {
      setErr(String((e as Error).message || e))
    } finally {
      setBusy(false)
    }
  }
  const [okMsg, setOkMsg] = useState('')          // 生成成功提示
  const [genStart, setGenStart] = useState(0)     // 生图开始时间（进度估算用）
  const [imgStyle, setImgStyle] = useState<string>('')   // 生图风格（提示词前缀）
  const defaultImageModel = useApp((s) => s.imageModel)   // 设置页配置的默认生图模型
  // 新建节点不锁死固定模型：优先用**用户实际最常用**的那个（按生成次数推荐），
  // 没有历史时才回落到设置页的默认项。
  /* ⚠️ 用户手动选过模型的标记：外接模型列表异步到达后的「补推荐」不能覆盖用户的选择。 */
  const imgPickedRef = useRef(false)
  const [imgModel, setImgModel] = useState(() => {
    const saved = (d.meta as Record<string, any> | undefined)?.genImageModel
    if (saved) return saved
    /* ⚠️ 这里初值算的时候 `customImageModels` 还是空数组（外接模型是异步拉的），
       所以**外接模型根本不在候选里** → recommendModel 永远选不到它
       （用户报「上次用的是外接模型，这次没推荐外接模型」）。
       真正生效的推荐放在下面的 effect 里（那时候选已完整）。 */
    return recommendModel(IMAGE_MODELS.map((m) => m.value), defaultImageModel)
  })
  /* 外接模型列表到达后补一次推荐（此刻候选里才有 custom:<id>）。
     条件：这个节点没定过模型（meta.genImageModel 为空）且用户本轮没手动选过。 */
  useEffect(() => {
    if (!customImageModels.length) return
    if ((d.meta as Record<string, any> | undefined)?.genImageModel) return
    if (imgPickedRef.current) return
    const cands = IMAGE_MODELS.map((m) => m.value)
      .concat(customImageModels.map((m: { id: string }) => `custom:${m.id}`))
    setImgModel((cur) => recommendModel(cands, cur))
  }, [customImageModels])
  const initialHistory = (d.meta?.imageHistory as string[] | undefined) || []
  const [fileId, setFileId] = useState(d.fileId || '')
  const [name, setName] = useState(d.title || '')
  const [history, setHistory] = useState<string[]>(
    initialHistory.length ? initialHistory : (d.fileId ? [d.fileId] : []),
  )
  const [busy, setBusy] = useState(false)
  const [genOpen, setGenOpen] = useState(false)
  /* 取消选中时把「临时叫出的输入框」收起来（与视频节点同一套）：
     否则下次选中节点时 composer 会自己又弹出来，把图片盖住。 */
  useEffect(() => {
    if (!selected) setGenOpen(false)
  }, [selected])
  /** 提示词放大浮层是否开着（用途同视频节点：撑住 composer 不被卸载） */
  const [promptExpanded, setPromptExpanded] = useState(false)
  /* 顶部放大按钮 → MentionEditor 的放大编辑（每次点击 +1） */
  const [expandSignal, setExpandSignal] = useState(0)
  /* 浮层内点发送 → 关闭浮层（每次 +1） */
  const [closeSignal, setCloseSignal] = useState(0)
  const [prompt, setPrompt] = useState(d.content || '')
  const [ratio, setRatio] = useState((d.meta as any)?.genRatio || '16:9')
  /* 生图参数组 —— 全部写进 node.meta.genParams，将来对接 API 直接可用。
     LibTV 参数面板的五组：画质 / 清晰度 / 背景 / 比例 / 生成数量。 */
  /* 参数 / 模型面板开着时，点画布空白自动收起（两个面板互斥由按钮自己处理） */
  useEffect(() => {
    const close = () => { setParamMenu(false); setModelMenu(false) }
    window.addEventListener('canvas:blank-click', close)
    return () => window.removeEventListener('canvas:blank-click', close)
  }, [])

  const [paramMenu, setParamMenu] = useState(false)
  const [modelMenu, setModelMenu] = useState(false)
  /* 鼠标悬停在哪张参考图上 → 在它上方弹出放大预览（用户要求「鼠标靠近展示略缩图」）。
     x 是这颗胶囊相对 .ref-row 的 offsetLeft（.ref-row 是 relative），
     预览挂在 .ref-row 上而不是 .ref-track 里 —— 后者是滚动容器，会把预览裁掉。
     有值时还给 composer 挂 .composer-noclip，否则预览会被 composer 的 overflow 裁掉。 */
  const [hoverRef, setHoverRef] = useState<{ fid: string; x: number } | null>(null)
  /* 悬停「文本节点」胶囊 → 圆角正方形内容预览（与视频节点同一套，用户 2026-10-18） */
  const [textHover, setTextHover] = useState<{ id: string; x: number } | null>(null)
  /* LibTV「全能参考」面板：composer 底栏胶囊 或 输入框里打 @ 都会打开。
     锚点元素存在时才挂面板（useAnchoredPopup 负责 fixed 定位 + 点外部关闭）。 */
  const [refPickAnchor, setRefPickAnchor] = useState<HTMLElement | null>(null)
  const [refPickOpen, setRefPickOpen] = useState(false)
  /** 提示词输入框句柄（插入引用令牌走光标处） */
  const imgPrompt = useRef<RefPromptHandle | null>(null)
  /* ⚠️ ref 回调必须**稳定**：直接写 `ref={setRefPickAnchor as unknown as (el) => void}`
     每次渲染都是新函数 → React 会先回调(null)、再回调(元素)，
     面板锚点被置空 → 面板在任意一次 setState 后直接消失（点素材「没反应」就是这个）。*/
  const pickAnchorRef = useCallback((el: HTMLElement | null) => { setRefPickAnchor(el) }, [])
  /* 参考行容器（预览的定位基准）：上方空间不够时预览自动改为向下弹，
     否则节点在画布上方时预览被推出视口顶部 → 用户看到「鼠标靠近没反应」。*/
  const [refRowEl, setRefRowEl] = useState<HTMLDivElement | null>(null)
  const refRowRef = useCallback((el: HTMLDivElement | null) => { setRefRowEl(el) }, [])
  const refZoomDir = useRefZoomFlip(refRowEl, { w: 190, h: 190 })
  const [quality, setQuality] = useState((d.meta as any)?.genParams?.quality || '标准画质')
  const [clarity, setClarity] = useState((d.meta as any)?.genParams?.clarity || '2K')
  const [bgMode, setBgMode] = useState((d.meta as any)?.genParams?.background || '自动')
  const [genCount, setGenCount] = useState((d.meta as any)?.genParams?.count || 1)
  const genParams = { quality, clarity, background: bgMode, count: genCount }
  const [genBusy, setGenBusy] = useState(false)
  /** 「点发送」的**立即**反馈：覆盖 POST 还没回来的那 1.5~3s 空窗期。
   *  ⚠️ 原来 `genBusy` 在 POST 返回的瞬间就被置 false（见 generate() 里
   *  `setGenBusy(false)`），于是「点发送 → 浮层出现」之间有 2.5s 什么都不显示
   *  → 用户报「点了没反应、要等一段时间才有反应」。 */
  const [genSubmitting, setGenSubmitting] = useState(false)
  /** 真正在后台生成（任务已提交、正在轮询）时才显示百分比进度 */
  const genRunning = genBusy && !genSubmitting
  const [pendingTask, setPendingTask] = useState('')   // 后端生图任务 id（刷新后据此接回）

  /* 生成状态 → 上游连线流光（用户 2026-10-18：
     「生成视频和生成图片的时候出现粒子效果，成功生成后结束粒子效果」）。
     ⚠️ 用 effect 监听而不是在每个 setGenBusy 处手动派发 ——
        生成状态的切换点散落在 generate / watchTask / finally 等七八处，
        逐个加极易漏（漏一处这条边就不亮）。
        `genBusy || genSubmitting` 覆盖「点发送 → POST 返回」的提交空窗期。 */
  useEffect(() => {
    const on = genBusy || genSubmitting
    window.dispatchEvent(new CustomEvent('node:generating', { detail: { id, on } }))
  }, [genBusy, genSubmitting, id])
  /* ⚠️ 预估别给太小：实测外接生图（agnes-image-2.5-flash）真要 30~60s，
     估 12s 的话进度条 4 秒就冲到 96% 封顶、然后干等 → 用户报「卡在 96% 没反应」。
     ⚠️ 计时判据用 **`pendingTask`（后端任务 id）**，不要只用 genRunning：
        `generate()` 的 finally 里 `setGenBusy(false)`，POST 一返回 genRunning 就变 false
        → 进度条立刻归零、整段后台生成期间都不再动（用户看到的是「点完就 0%」）。
        `pendingTask` 从 POST 返回一直挂到任务结束（watchTask 里清），
        才是「后台真的在生成」的真实信号。 */
  const pctFrom = genRunning || !!pendingTask ? genStart : 0
  const imgPct = useGenPct(pctFrom, 45)   // hook 必须在顶层调用

  /* 生图进度上报的 ref（effect 本身要等 err 声明完再放，见下方）。 */
  const genTaskKeyRef = useRef('')
  const [err, setErr] = useState('')

  /* 把生图进度上报到「生成进度中心」（用户 2026-10-18：
     「AI 对话栏点开启后要能拿到生成进度的最新信息」）。

     ⚠️⚠️ 判据必须是 **`pendingTask`（后端任务 id）**，不能用 `genBusy`：
        `generate()` 的 finally 里写着 `setGenBusy(false)`，POST 一返回就关掉了
        （浮层只是靠 pendingTask 继续留着）。拿 genBusy 当判据会出现：
           点发送 → POST 返回 → genBusy 变 false → 这里立刻把任务判成「失败」收尾，
           而后台其实还在生成 —— 对话栏里表现为「闪一下就没了 / 变成失败」。
        `genBusy || genSubmitting` 只用来**补上「点发送 → POST 返回」的空窗期**。 */
  useEffect(() => {
    const on = !!pendingTask || genBusy || genSubmitting
    if (on) {
      if (!genTaskKeyRef.current) {
        genTaskKeyRef.current = genStartTask({
          nodeId: id, kind: 'image', title: name || d.title || '图片生成',
        })
      }
      genPushProgress(genTaskKeyRef.current, imgPct)
    } else if (genTaskKeyRef.current) {
      // 只有拿到 fileId 才算成功，否则按失败报（对话栏要能区分这两种）
      if (fileId) genFinishTask(genTaskKeyRef.current, { fileId, title: name || fileId })
      else genFailTask(genTaskKeyRef.current, err || '生成失败')
      genTaskKeyRef.current = ''
    }
  }, [pendingTask, genBusy, genSubmitting, imgPct, id, fileId, name, err, d.title])
  /* 节点被删 → 清掉它名下未完成的任务，否则对话栏会一直挂着幽灵进度 */
  useEffect(() => () => genDropTask(id), [id])
  // 参考图：可由框选菜单「新增图片节点」写入 meta.refImages；面板里可指定用哪一张
  const [refImages, setRefImages] = useState<string[]>(
    (d.meta?.refImages as string[] | undefined) || [],
  )
  const [activeRef, setActiveRef] = useState<string>((d.meta?.refImage as string | undefined) || '')
  const refInputRef = useRef<HTMLInputElement>(null)

  // 与视频节点一致：点击画布空白处时收起展开面板，回到默认只显示图片；
  // 底部 Dock 的主按钮会派发 node-panel:open 来打开选中节点的面板
  useEffect(() => {
    const close = () => setGenOpen(false)
    const open = (e: Event) => { if ((e as CustomEvent).detail === id) setGenOpen(true) }
    window.addEventListener('node-panel:close', close)
    window.addEventListener('node-panel:open', open)
    return () => {
      window.removeEventListener('node-panel:close', close)
      window.removeEventListener('node-panel:open', open)
    }
  }, [id])

  // 找出与当前图片节点相连的文本节点（任意方向）
  const connectedRefs = edges
    .filter((e) => e.target === id || e.source === id)
    .map((e) => nodes.find((n) => n.id === (e.source === id ? e.target : e.source)))
    .filter((n): n is NonNullable<typeof n> => !!n)
  const connectedTexts = connectedRefs.filter((n) => n.type === 'text' && n.data.content)

  // 上游连过来的图片节点：默认直接当作参考图（对齐 LibTV 的连线即引用）
  // 保留**节点**而不只是 fileId：双击参考图要能聚焦回那个上游节点（用户要求）。
  const upstreamRefNodes = connectedRefs
    .filter((n) => n.type === 'image' && !!(n.data as WorkbenchNodeData).fileId)
  const upstreamRefs = upstreamRefNodes.map((n) => ((n.data as WorkbenchNodeData).fileId as string))
  // fileId → 上游节点 id：双击参考图缩略图时用它把视口拉回那个节点
  const upstreamNodeOf = (fid: string) =>
    upstreamRefNodes.find((n) => (n.data as WorkbenchNodeData).fileId === fid)?.id || ''

  // 提交一张新图（上传/生成）到当前节点，并追加到历史
  const commitFile = (newId: string, newName: string, extraMeta: Record<string, unknown> = {}) => {
    const nextHistory = history.includes(newId) ? history : [...history, newId]
    setHistory(nextHistory)
    setFileId(newId)
    setName(newName)
    window.dispatchEvent(new CustomEvent('node:update', {
      detail: {
        id,
        patch: {
          fileId: newId,
          title: newName,
          meta: { ...d.meta, ...extraMeta, imageHistory: nextHistory },
        },
      },
    }))
  }

  /* ⚠️ `selectFile` / `removeFromHistory` 已随「历史缩略图切换」一起删除
     （用户 2026-10-21：「这个功能删除掉」）。`history` 本身仍在用 ——
      它决定「节点算不算已经有图」（composer 是否显示、是否出功能条）。 */

  const openGen = () => {
    if (!prompt.trim() && connectedTexts.length > 0) {
      setPrompt(connectedTexts.map((n) => n.data.content).join('\n\n'))
    }
    setGenOpen(true)
  }

  // 参考图列表变更 → 写回节点 meta（面板里"指定"哪张也存 meta.refImage）
  const saveRefs = (nextRefs: string[], nextActive: string) => {
    setRefImages(nextRefs)
    setActiveRef(nextActive)
    window.dispatchEvent(new CustomEvent('node:update', {
      detail: { id, patch: { meta: { ...d.meta, refImages: nextRefs, refImage: nextActive } } },
    }))
  }

  const addRefImage = async (f: File) => {
    try {
      const r = await api.upload(f, 'image')
      const next = refImages.includes(r.id) ? refImages : [...refImages, r.id]
      saveRefs(next, activeRef || r.id)
    } catch (e) { alert(`上传参考图失败：${(e as Error).message}`) }
  }

  const removeRefImage = (fid: string, alsoStripText = true) => {
    const next = refImages.filter((x) => x !== fid)
    saveRefs(next, activeRef === fid ? (next[0] || '') : activeRef)
    // 同步把提示词里的 @图片N 标签摘掉（只解绑引用，**不删素材库原图**）
    if (alsoStripText) {
      const idx = orderedRefs.indexOf(fid)
      if (idx >= 0) setPrompt((prev) => stripRefTokens(prev, idx + 1))
    }
  }

  /** 从素材库选一张加为参考图，并像 LibTV 那样往提示词里插一个「图片 N」令牌 */
  const addRefById = (fid: string) => {
    const next = refImages.includes(fid) ? refImages : [...refImages, fid]
    if (!refImages.includes(fid)) saveRefs(next, activeRef || fid)
    setRefPickOpen(false)      // 引用完自动收起面板（用户要求）
    // ⚠️ 序号按「加入之后」的顺序算（此时 state 还没更新）
    const order = activeRef && refImages.includes(activeRef)
      ? [activeRef, ...refImages.filter((x) => x !== activeRef)]
      : refImages
    appendRefToken(fid, next.length > refImages.length ? [...order, fid] : order)
  }
  const appendRefToken = (fid: string, order?: string[]) => {
    const idx = (order || refImages).indexOf(fid)
    if (idx < 0) return
    const token = `@图片${idx + 1}`
    // 有输入框句柄就在**光标处**插入（用户在文本中间选参考图，不会被甩到末尾）
    if (imgPrompt.current?.insertToken) imgPrompt.current.insertToken(token)
    else setPrompt((prev) => appendTokenKeepingAt(prev, token))
  }
  /** 素材名（缩略图 title / 面板「已引用」用）：有参考图时才去素材库查一次 */
  const [refNameMap, setRefNameMap] = useState<Record<string, string>>({})
  const nameOfRef = (fid: string) => refNameMap[fid] || ''
  useEffect(() => {
    if (!refImages.length) { setRefNameMap({}); return }
    let stop = false
    fetch('/api/files').then((r) => r.json()).then((res) => {
      if (stop) return
      setRefNameMap(Object.fromEntries(
        (res.files || []).map((f: { id: string; name: string }) => [f.id, f.name])))
    }).catch(() => { /* 忽略 */ })
    return () => { stop = true }
  }, [refImages])

  // ── 参考图拖拽排序（BeefTV：拖动左侧手柄，落点高亮）──
  const [draggingRef, setDraggingRef] = useState('')
  const [dropRefTarget, setDropRefTarget] = useState('')
  /** 把 from 移到 to 的位置；新顺序写回 refImages，主参考图（activeRef）跟着它走 */
  /** 把参考图 from 挪到 to 原来那一格，返回**新的顺序**；没有实际变化返回 null。
      注意**相邻**互换是「没动」（同一结果），调用方要靠返回值判断。 */
  const reorderRefs = (from: string, to: string): string[] | null => {
    if (from === to) return null
    const next = [...refImages]
    const fi = next.indexOf(from)
    const ti = next.indexOf(to)
    if (fi < 0 || ti < 0) return null
    next.splice(fi, 1)
    // 让 from 落到 to 原来的那一格：from 在 to 前面时 to 会左移一格，插入位置要跟着 -1。
    // （只写 `splice(next.indexOf(to),0,from)` 的话，**往后拖**会被原样插回 to 前面 = 白拖）
    next.splice(fi < ti ? ti - 1 : ti, 0, from)
    if (next.every((v, i) => v === refImages[i])) return null
    return next
  }
  /** 拖动排序的提交口。
      ⚠️ 第一位是「主参考图」（orderedRefs 永远把它钉在最前），所以拖动时
      必须同步维护 activeRef，否则「把某张拖到第一位」会**看起来毫无反应**。 */
  const commitRefOrder = (from: string, to: string) => {
    const next = reorderRefs(from, to)
    if (!next) return false
    const head = orderedRefs[0]
    saveRefs(next, head === to ? from : (activeRef === from ? next[0] : activeRef))
    return true
  }

  /* 拖动排序参考图。
     交互：**鼠标直接拖**（移动超过 6px 开始）；**触屏先长按 380ms** 再拖
     （否则一动就变成页面滚动/轨道横滑）。
     用户明确要的是「拖动调整顺序」——之前做成长按才能拖，结果**双击**时按住稍久
     就会误触发排序，双击聚焦就废了。现在双击不含位移 = 不会触发拖动。

     ⚠️ 关键实现细节：**不要一边拖一边实时换位**。换了位置胶囊会重新排布、
     指针底下的目标也跟着变，来回弹几次最终顺序又回去了（踩过）。
     正确做法：按下时记住所���胶囊的**中点 x**，拖动时只算「指针离哪个最近」
     并高亮它（`.ref-chip[data-drop-target]`），松手时**只提交一次**换位。
     另：`.ref-chip` 用 `touch-action:pan-x`，排序态 `none`（见 index.css）。 */
  const pressStart = useRef({ x: 0, y: 0 })
  const pressFid = useRef('')
  const pressTimer = useRef(0)
  const pressed = useRef(false)
  const dragState = useRef<{
    fid: string
    slots: { fid: string; mid: number }[]
    hover: string
  } | null>(null)
  const dragged = useRef(false)
  const blockedClickRef = useRef(false)   // 拖过之后屏蔽紧随的那一次 click
  const clearPress = () => {
    window.clearTimeout(pressTimer.current)
    pressTimer.current = 0
  }

  const onChipPointerDown = (fid: string) => (e: React.PointerEvent) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return
    pressStart.current = { x: e.clientX, y: e.clientY }
    pressFid.current = fid
    pressed.current = true
    dragged.current = false
    const beginDrag = () => {
      const chips = Array.from(document.querySelectorAll(
        '.react-flow__node.selected .ref-row .ref-chip')) as HTMLElement[]
      const slots = chips.map((c) => {
        const r = c.getBoundingClientRect()
        return { fid: c.getAttribute('data-fid') || '', mid: r.x + r.width / 2 }
      })
      dragState.current = { fid, slots, hover: '' }
      dragged.current = true
      setDraggingRef(fid)          // 进入排序态（样式变淡 + touch-action:none）
      setHoverRef(null)            // 排序时不再弹放大预览
      // 排序态才捕获指针：滑出原胶囊也能继续收到 move/up。
      // ⚠️ 绝不能在 pointerdown 里就 setPointerCapture —— 那会吃掉 click，
      //    胶囊上的「设为主参考图 / 移出」按钮就永远点不动了。
      try { (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId) } catch { /* 忽略 */ }
    }
    clearPress()
    // 触屏才需要长按阈值；鼠标靠 pointermove 的移动阈值直接开拖
    if (e.pointerType !== 'mouse') pressTimer.current = window.setTimeout(beginDrag, 380)
  }

  const onChipPointerMove = (e: React.PointerEvent) => {
    if (pressTimer.current) {                     // 触屏：长按还没到就移动 → 取消
      const dx = e.clientX - pressStart.current.x
      const dy = e.clientY - pressStart.current.y
      if (dx * dx + dy * dy > 36) clearPress()
      return
    }
    if (!dragState.current) {
      if (!pressed.current) return
      const dx = e.clientX - pressStart.current.x
      const dy = e.clientY - pressStart.current.y
      if (dx * dx + dy * dy <= 36) return          // ≈ 6px 之内还只是普通点击
      const chips = Array.from(document.querySelectorAll(
        '.react-flow__node.selected .ref-row .ref-chip')) as HTMLElement[]
      const slots = chips.map((c) => {
        const r = c.getBoundingClientRect()
        return { fid: c.getAttribute('data-fid') || '', mid: r.x + r.width / 2 }
      })
      const fid = chips.find((c) => c.contains(e.target as Node))?.getAttribute('data-fid')
        || pressFid.current
      dragState.current = { fid: fid || '', slots, hover: '' }
      dragged.current = true
      setDraggingRef(fid || '')
      setHoverRef(null)
      try { (e.target as HTMLElement).setPointerCapture?.(e.pointerId) } catch { /* 忽略 */ }
    }
    const st = dragState.current
    if (!st) return
    let hit = st.slots[0]
    let best = Infinity
    for (const sl of st.slots) {
      const d = Math.abs(sl.mid - e.clientX)
      if (d < best) { best = d; hit = sl }
    }
    st.hover = hit ? hit.fid : ''
    setDropRefTarget(hit && hit.fid !== st.fid ? hit.fid : '')
  }

  const onChipPointerUp = () => {
    const st = dragState.current
    // 只在松手时提交一次换位（拖动过程中只高亮）
    if (st && st.hover && st.hover !== st.fid) reorderRefs(st.fid, st.hover)
    dragState.current = null
    pressed.current = false
    clearPress()
    setDraggingRef('')
    setDropRefTarget('')
    // 让紧随其后的 click 失效（刚刚是一次拖动排序，不是「设为主参考图」）
    if (dragged.current) {
      dragged.current = false
      window.setTimeout(() => { blockedClickRef.current = true }, 0)
    }
  }

  /** 把提示词里的 @图片N / @图N 转成豆包认识的「参考图N」（保留引用） */
  const preparePrompt = (text: string): string =>
    text
      .replace(/@(?:图|图片)(\d+)(?:[（(][^）)]*[）)])?/g, (_m, n: string) => `参考图${n}`)
      .replace(/@背景(\d+)/g, (_m, n: string) => `参考背景${n}`)
      .replace(/@音频(\d+)/g, (_m, n: string) => `参考音频${n}`)

  // 实际发送顺序：被【指定】的那张排第一，其余保持列表顺序；@图片N 的序号就是这个顺序
  const orderedRefs = refImages.length
    ? (activeRef && refImages.includes(activeRef)
      ? [activeRef, ...refImages.filter((f) => f !== activeRef)]
      : refImages)
    : []

  /* ⚠️⚠️ **合并「上游连线」+「手动上传」的参考图，按 fid 去重**（用户 2026-10-22：
     「一张参考图图片节点出现两个略缩图」—— 同一张图既是连线的、又是手动加的，
     之前两段各画一遍 → 同一张图出现两次。
     同一 fid 两边都有时**按手动素材处理**（用户确认）→ 删除按钮删素材。 */
  const mergedRefs = useMemo(() => {
    const manualSet = new Set(orderedRefs)
    const upstreamSet = new Set(upstreamRefs)
    const list: { fid: string; manual: boolean }[] = []
    for (const fid of upstreamRefs) list.push({ fid, manual: manualSet.has(fid) })
    for (const fid of orderedRefs) if (!upstreamSet.has(fid)) list.push({ fid, manual: true })
    return list
  }, [upstreamRefs, orderedRefs])

  /** 断开「上游连线」这条参考：走既有的 CUT_EDGE_EVENT（含后端标记） */
  const cutUpstreamEdge = (fid: string) => {
    const srcId = upstreamNodeOf(fid)
    if (!srcId) return
    const e = rf.getEdges().find((x) => x.source === srcId && x.target === id)
    if (e) window.dispatchEvent(new CustomEvent(CUT_EDGE_EVENT, { detail: { id: e.id } }))
  }

  /**
   * **面板展示 / 令牌序号 / 解绑 三处必须用同一份列表。**
   * 之前面板展示用 `orderedRefs.length ? orderedRefs : upstreamRefs`，
   * 而 onInsert 却传 `orderedRefs` —— 参考图只有上游连线那一张时（用户连线过来的图，
   * refImages 是空的），面板能看见这张图，但 appendRefToken 里
   * `orderedRefs.indexOf(fid) === -1` → **直接 return，点一下什么都不插**
   * （用户报的「引用后没有插入标签」）。
   */
  const effRefs = orderedRefs.length ? orderedRefs : upstreamRefs
  /** 这张参考图是不是「连线来的」——连线来的不能在这里删/排序（要动连线） */
  const isUpstreamRef = (fid: string) => !refImages.includes(fid) && upstreamRefs.includes(fid)

  const imgDrag = useRefRowDrag(orderedRefs, commitRefOrder)
  const upload = async (f: File) => {
    setBusy(true)
    try {
      const r = await api.upload(f, 'image')
      // 手动上传 = 换成用户自己的图，不再是「按生成比例定的尺寸」：
      // 清掉 sizedByRatio，让图片 onLoad 按原图重新贴合节点
      // （否则节点框架还锁着旧比例，新图又被框住留黑边）。
      commitFile(r.id, r.name, { sizedByRatio: false })
    } catch (e) { alert(`上传失败：${(e as Error).message}`) }
    finally { setBusy(false) }
  }

  /**
   * 用户切换比例 → 节点框架立即跟着变（不必等生成完）。
   * 之前只在 applyGenerated 里按比例调尺寸，结果「选了比例但节点不变」，
   * 用户看不出这个比例到底会出什么图 —— 选择与结果之间应该即时反馈。
   *
   * 同时置meta.sizedByRatio，让图片 onLoad 的「按原图反推」跳过，
   * 避免旧图比例把刚选的比例顶掉。
   */
  const applyRatio = useCallback((v: string) => {
    setRatio(v)
    const sized = sizeForRatio(v)
    const prevW = (d.width as number) || 580
    const prevH = (d.height as number) || 320
    rf.setNodes((nds: any[]) => nds.map((n) => {
      if (n.id !== id) return n
      const nm = (n.data?.meta || {}) as Record<string, any>
      return {
        ...n,
        data: {
          ...n.data,
          width: sized.w,
          height: sized.h,
          meta: { ...nm, genRatio: v, sizedByRatio: true },
        },
      }
    }))
    // 保持节点中心不动，否则会朝右下方生长、连线看起来被拽歪
    rf.setNodes((nds: any[]) => nds.map((n) => (
      n.id === id
        ? { ...n, position: {
            x: Math.round(n.position.x + (prevW - sized.w) / 2),
            y: Math.round(n.position.y + (prevH - sized.h) / 2) } }
        : n)))
  }, [d.width, d.height, id, rf])

  /**
   * 把生成结果写回本节点。
   * 同步提交与后台轮询两条路径共用，保证行为完全一致
   * （参数写在 submit 里，刷新后从任务的 params 还原）。
   */
  const applyGenerated = useCallback((fid: string, ps: {
    prompt: string; ratio: string; refIds: string[];
    style: string; quality: string; clarity: string; bg: string; count: number; model: string
  }) => {
    const genTime = new Date().toLocaleString()
    // 生成成功才计一次频率：新建节点时按次数推荐模型（不再锁死设置项）
    markModelUsed(ps.model)
    setHistory((old) => [...old.filter((h) => h !== fid), fid])
    // 按用户所选比例调整节点框架：面积守恒，保证任何比例下视觉体量一致
    const sized = sizeForRatio(ps.ratio)
    const prevW = (d.width as number) || 580
    const prevH = (d.height as number) || 320
    rf.setNodes((nds: any[]) => nds.map((n) => {
      if (n.id !== id) return n
      const nm = (n.data?.meta || {}) as Record<string, any>
      return {
        ...n,
        data: {
          ...n.data,
          fileId: fid,
          width: sized.w,
          height: sized.h,
          meta: {
            ...nm,
            imageHistory: [...(nm.imageHistory || []).filter((x: string) => x !== fid), fid],
            refImages: ps.refIds,
            refImage: ps.refIds[0] || '',
            genPrompt: ps.prompt,
            genRatio: ps.ratio,
            genStyle: ps.style,
            genParams: { quality: ps.quality, clarity: ps.clarity,
                         background: ps.bg, count: ps.count },
            genImageModel: ps.model,
            genModel: ps.model,
            genRef: ps.refIds.join(','),
            genTime,
            // 记录「尺寸由比例决定」，图片 onLoad 的按原图反推逻辑要跳过，
            // 否则它会把这套比例覆盖回固定高度 320。
            sizedByRatio: true,
          },
        },
      }
    }))
    // 尺寸变了，要保持节点中心不动，否则节点会朝右下方生长、连线看起来被拽歪
    rf.setNodes((nds: any[]) => nds.map((n) => {
      if (n.id !== id) return n
      return {
        ...n,
        position: {
          x: Math.round(n.position.x + (prevW - sized.w) / 2),
          y: Math.round(n.position.y + (prevH - sized.h) / 2),
        },
      }
    }))
    setFileId(fid)
    setName(`${fid}.png`)
    setGenOpen(false)
  }, [d.width, d.height, id, rf])

  /** 轮询任务直到完成：提交后、以及页面刷新后都靠它把结果接回来
   *  startedAtMs：进度计时基准。刷新恢复时传任务的 created_at，
   *  否则进度条会从 0% 重新开始跑（用户看到「明明已经40% 了，刷新一下又变0%」）。 */
  /**
   * ⚠️ `applyGeneratedRef` 是为了让 `watchTask` 不再依赖 `applyGenerated`。
   *
   * 真实故障（2026-01-17 实测）：`applyGenerated` 的依赖里有 `d.width/d.height`，
   * 而它自己**会写这两个值**（按比例改节点尺寸）→ 生成完成的那一刻
   * `applyGenerated` 被重建 → `watchTask`（依赖它）也跟着重建 →
   * 正在 `setTimeout` 队列里排着的 `tick` 闭包被换掉，
   * 轮询链**断在中间** → 后面那行 `setGenBusy(false)` 永远执行不到
   * → 图片已经显示出来了，「生成中 X%」浮层却还盖在图上、百分比停住不动。
   *
   * 用 ref 转发后，`watchTask` 的依赖变成空的（`[]`），闭包不会被换掉。
   */
  const applyGeneratedRef = useRef(applyGenerated)
  useEffect(() => { applyGeneratedRef.current = applyGenerated }, [applyGenerated])

  const watchTask = useCallback((
    tid: string, ps: Parameters<typeof applyGenerated>[1], startedAtMs?: number,
  ) => {
    if (!tid) return
    if (startedAtMs) setGenStart(startedAtMs)
    const tick = async () => {
      try {
        const r = await api.get(`/api/tasks/${tid}`)
        const t = r as {
          status: string; result?: { file_id?: string }; error?: string
          created_at?: string
        }
        if (t.status === 'done' && t.result?.file_id) {
          applyGeneratedRef.current(t.result.file_id, ps)
          // ⚠️ 不要在提示里带模型名（用户要求「生成成功后，不要显示模型名」）：
          // 那句提示会一直挂在节点上方（2.4s），而此时进度条刚归零，
          // 两者叠在一起看着就像「卡在 96% 没反应」。
          /* 同上：图片成功也不再在节点下方显示小字，日志里有一条「图片生成完成」 */
          setPendingTask('')
          setGenStart(0)
          // ⚠️ 这里原来**漏了 setGenBusy(false)** → 图片已经显示出来了，
          // 「生成中 X%」浮层却还盖在图上、且百分比停在 36% 不再动
          // （实测：任务完成后 15 秒仍显示「生成中」，用户报「卡在 36%」）。
          // genBusy 是 GenOverlay 的唯一开关，必须在这里关掉。
          setGenBusy(false)
          return
        }
        if (t.status === 'failed') {
          setErr(String(t.error || '生成失败'))
          setPendingTask('')
          setGenStart(0)
          setGenBusy(false)      // 同上：失败也要收起浮层
          return
        }
      } catch { /* 网络抖动，下一轮再试 */ }
      setTimeout(() => tick(), 2500)
    }
    tick()
    // 依赖为空：轮询链不能在生成过程中被换掉（见上方 applyGeneratedRef 注释）
  }, [])

  // ── 刷新恢复：把本节点「未完成的生图任务」接回来继续等 ──────────────
  // 生图已改成任务制，任务状态在后端 tasks 表里。刷新/关标签页再回来时，
  // 这里查出该节点还没结束的任务并重新挂上轮询 —— 生成结果不会丢。
  useEffect(() => {
    let stop = false
    const resume = async () => {
      try {
        const cid = canvasId()
        if (!cid) return
        const r = await api.get(`/api/tasks?canvas_id=${cid}`)
        const t = (r.tasks || []).find((x: {
          source_node_id: string; provider: string; status: string; created_at?: string
        }) => x.source_node_id === id && x.provider === 'image'
                  && ['queued', 'running'].includes(x.status))
        if (!t || stop) return
        const p = (t.params || {}) as Record<string, any>
        const gp = (p.params || {}) as Record<string, any>
        setPendingTask(t.id)
        setGenBusy(true)
        // 用任务创建时间当进度计时基准，刷新后进度不会从 0% 重跑
        const createdMs = t.created_at ? Date.parse(t.created_at) : undefined
        watchTask(t.id, {
          prompt: p.prompt || '', ratio: p.ratio || '1:1',
          refIds: p.ref_file_ids || [], style: gp.style || '',
          quality: gp.quality || '', clarity: gp.clarity || '',
          bg: gp.background || '', count: gp.count || 1,
          model: p.model || '',
        }, Number.isFinite(createdMs) ? createdMs : undefined)
      } catch { /* ignore */ }
    }
    resume()
    // 兜底：任务在跑时每 5 秒再确认一次（watchTask 已在轮询，这里只防漏挂）
    const timer = setInterval(resume, 5000)
    return () => { stop = true; clearInterval(timer) }
  }, [id, watchTask])

  /* ⚠️ 函数级重入锁：**不依赖按钮 disabled**。
     键盘回车、快速双击都能在 React 更新 disabled 之前再触发一次 onClick，
     那样就会提交两次 → 上游被调两次。 */
  const genLockRef = useRef(false)

  const generate = async () => {
    if (genLockRef.current) return
    genLockRef.current = true
    // 提示词来源：上游连过来的文本节点 + 自己在输入框写的（两者合并，上游在前）
    const upstream = connectedTexts
      .map((n) => ((n.data as WorkbenchNodeData).content as string) || '')
      .filter(Boolean)
    const own = prompt.trim()
    const raw = [...upstream, own].filter(Boolean).join('\n\n')
    if (!raw) {
      genLockRef.current = false
      setErr('请填写提示词，或连接一个文本节点自动读取')
      return
    }
    setGenBusy(true); setGenSubmitting(true); setErr(''); setGenStart(Date.now())
    /* 提交状态在 try/catch 里都要用 → 声明在 try 外 */
    let metaNow: Record<string, unknown> = {}
    /* 幂等键 + 提交状态写进**节点 meta**（随画布保存 → 刷新不丢）。
       上次结果未知时复用同一个 op id，后端按 client_op_id 去重，不会重复出图。 */
    const curMeta = ((data?.meta ?? {}) as Record<string, unknown>)
    const { opId, reused } = resolveClientOperation(id, 'i', curMeta)
    metaNow = writeSubmitMeta(id, curMeta, {
      [SUBMIT_META.opId]: opId,
      [SUBMIT_META.state]: 'submitting',
      [SUBMIT_META.stage]: reused
        ? '正在提交生成任务（沿用上次未确认的提交）'
        : SUBMIT_STAGE_TEXT.submitting,
    })
    try {
      // @图片N / @图N → 参考图N（豆包引用写法），并保留在提示词里
      const styleHint = IMAGE_STYLES.find((x) => x.value === imgStyle)?.hint || ''
      const text = [styleHint, preparePrompt(raw)].filter(Boolean).join('，')
      // 参考图：有列表就整批发（Seedream 支持多张）；否则回退到节点自身图片
      // 参考图优先级：手动指定 > 上游连过来的图片 > 节点自身图片
      /* ⚠️ **发给豆包前过滤掉预设的占位 fileId**（`preset-frame-start` / `preset-frame-end`）。
         这些是"还没上传真图"的空位，把假 id 塞给豆包会报错。
         ⚠️ 过滤只发生在**这里**（传输层），不能提前到 `upstreamIds` ——
            那样 composer 里的参考缩略图也会一起消失（用户 2026-10-22 报过）。 */
      const isPlaceholderFid = (f: string) => String(f).startsWith('preset-frame-')
      const dropPlaceholders = (arr: string[]) => arr.filter((f) => !!f && !isPlaceholderFid(f))
      const refsToSend = dropPlaceholders(
        orderedRefs.length
          ? orderedRefs
          : upstreamRefs.length
            ? Array.from(new Set([...upstreamRefs, ...(fileId ? [fileId] : [])]))
            : (fileId ? [fileId] : [])
      )
      const r = await api.post('/api/generate/image', {
        canvas_id: canvasId(),
        source_node_id: id,
        prompt: text,
        ratio,
        model: imgModel,
        ref_file_ids: refsToSend,
        // 幂等键：点击那一刻生成，本次提交的重试沿用同一个值。
        // 网络抖动导致的重发不会变成第二次付费调用（后端按此键去重）。
        client_op_id: opId,
        /* force=1：用户手动点「生成」是明确意图，不该被 10 分钟内容级去重吞掉 */
        force: true,
        // 参数组全量提交：豆包现在只吃 ratio，其余字段后端先留存，
        // 换成别的生图 API 时无需再改前端。
        params: { quality, clarity, background: bgMode, count: genCount,
                  style: imgStyle },
      })
      // 任务制：立刻返回 task_id，生成在后台跑。
      // 之前用同步 POST，生成中刷新页面会让浏览器 abort 掉请求 ——
      // 上游照样在跑并计费，但结果永远回不来（用户表现为「刷新一下就丢了」）。
      // 改成任务后，状态存在后端 tasks 表，刷新后下面的轮询能接上。
      const taskId = String(r?.task_id || '')
      // 已受理 → 清掉 op id（下次点击才是新任务），留下 accepted 标记
      metaNow = writeSubmitMeta(id, metaNow, {
        [SUBMIT_META.opId]: undefined,
        [SUBMIT_META.state]: 'accepted',
        [SUBMIT_META.stage]: undefined,
      })
      setPendingTask(taskId)
      // ⚠️ 这里**不要** setGenBusy(false)：一关浮层就出现空窗。
      // 改成只结束「提交态」—— 浮层继续留着，交给 watchTask 的 done/failed 关闭。
      setGenSubmitting(false)
      watchTask(taskId, {
        prompt: text, ratio, refIds: refsToSend, style: imgStyle,
        quality, clarity, bg: bgMode, count: genCount, model: imgModel,
      })
    } catch (e) {
      const raw = String((e as Error).message || e)
      if (submissionAcceptanceUnknown(e)) {
        /* 结果未知（断网 / 408 / 5xx）：保留 op id →
           再点一次会复用同一个提交，后端返回原任务，不会重复出图/扣费。 */
        writeSubmitMeta(id, metaNow, {
          [SUBMIT_META.state]: 'unknown',
          [SUBMIT_META.stage]: SUBMIT_STAGE_TEXT.unknown,
        })
        setErr(`${raw} · ${UNKNOWN_HINT}`)
      } else {
        // 明确被拒（4xx / 409 冲突）→ 清掉 op id，下次以全新提交重来
        writeSubmitMeta(id, metaNow, {
          [SUBMIT_META.opId]: undefined,
          [SUBMIT_META.state]: 'rejected',
          [SUBMIT_META.stage]: undefined,
        })
        setErr(raw)
      }
    }
    finally { genLockRef.current = false; setGenBusy(false); setGenSubmitting(false) }
  }

  /* 连线上来的文本节点 → 参考栏里的胶囊（图标 + 悬停内容预览） */
  const textChips = connectedTexts.map((t) => (
    <span key={t.id} className="ref-chip ref-chip-text"
          title={`文本：${(t.data as WorkbenchNodeData).title || '文本节点'}`}
          onMouseEnter={(e) => setTextHover({
            id: t.id, x: (e.currentTarget as HTMLElement).offsetLeft,
          })}
          onMouseLeave={() => setTextHover(null)}>
      <FileText size={20} />
    </span>
  ))

  return (
    <div className="canvas-node relative" style={{ width: d.width || 580, minHeight: d.height || 320, ...(imgIntroStyle || {}) }}
          /* ⚠️⚠️ **双击节点空白处 → 聚焦并居中**（用户 2026-10-22，理由同视频节点）。 */ onDoubleClick={(e) => {
           if ((e.target as HTMLElement).closest('button, input, textarea, .node-title, .img-toolbar')) return
           e.stopPropagation()
           window.dispatchEvent(new CustomEvent('canvas:focus-node', { detail: { id } }))
         }}>
      {/* 默认端口（无 id）：老连线挂它上面，不能删 */}
      <PortHandle nodeId={id} type="target" />
      {/* 图片功能条：项目与顺序对齐 BeefTV `canvas-image-toolbar-tools.tsx`
          （section 分组 + group + order 三级；主栏放 process/viewpoint/lighting/portrait，工具项进「更多」）
          只有**上传或生成出图**后才有功能条（空节点没有可编辑的图） */}
      {selected && !!(fileId || history.length > 0) && (
      <div className="img-toolbar nodrag nowheel" onDoubleClick={(e) => e.stopPropagation()}>
        {/* ⚠️ 2026-10-21 用户：「图片节点功能栏替换图片，直接替换图片，取消可切换出现两个图片」。
           原来主栏第一位是「局部重绘」（点一下弹「即将上线」），最右端还有个
           「替换图片」的图标按钮 —— **同一个功能在一条功能条上出现两处**，
           而且主栏那个还是不可用的占位。现在：
           · 主栏第一位 → **替换图片**（真实可用，直接打开文件选择器换图）；
           · 删掉最右端那个重复的「替换图片」图标按钮。
           BeefTV 原布局里第一位确实是「局部重绘」，这里按用户要求让位给更常用的换图。*/}
      <button className="itb" title="替换图片：换成另一张图"
              onClick={(e) => { e.stopPropagation(); inputRef.current?.click() }}>
        <Upload size={12.5} /> 替换图片
      </button>
        <span className="itb-sep" />
        {/* 构图与尺寸：裁切 order=10 / 调整尺寸 order=20 */}
        <button className="itb" title="裁切（即将上线）"
                onClick={(e) => { e.stopPropagation(); notReady('裁切') }}>
          <Crop size={12.5} /> 裁切
        </button>
        <button className="itb" title="调整尺寸（即将上线）"
                onClick={(e) => { e.stopPropagation(); notReady('调整尺寸') }}>
          <Scaling size={12.5} /> 调整尺寸
        </button>
        <span className="itb-sep" />
        {/* 视角：多角度 order=20 / 打光 order=30 / 全景图 order=80 */}
        <button className="itb" title="多角度：拖动 3D 场景选机位，把角度写进提示词"
                onClick={(e) => { e.stopPropagation(); setAngleOpen(true) }}>
          <Hexagon size={12.5} /> 多角度
        </button>
        <button className="itb" title="打光（即将上线）"
                onClick={(e) => { e.stopPropagation(); notReady('打光') }}>
          <Sun size={12.5} /> 打光
        </button>
        <button className="itb" title="全景图（即将上线）"
                onClick={(e) => { e.stopPropagation(); notReady('全景图') }}>
          <PanelsTopLeft size={12.5} /> 全景图
        </button>
        <span className="itb-sep" />
        {/* 人像调整：表情调整 order=50 / 质感调整 order=60（NEW 徽章） */}
        <button className="itb" title="表情调整（即将上线）"
                onClick={(e) => { e.stopPropagation(); notReady('表情调整') }}>
          <Smile size={12.5} /> 表情调整
        </button>
        <button className="itb" title="质感调整（即将上线）"
                onClick={(e) => { e.stopPropagation(); notReady('质感调整') }}>
          <UserRound size={12.5} /> 质感调整 <em className="itb-new">NEW</em>
        </button>
        <span className="itb-sep" />
        {/* 拆分与标记：标注 order=40 / 宫格切分 order=45（宫格切分是真实可用功能） */}
        <button className="itb" title="标注（即将上线）"
                onClick={(e) => { e.stopPropagation(); notReady('标注') }}>
          <Pencil size={12.5} /> 标注
        </button>
        <button className="itb" title="宫格切分：把当前图按网格切成多张"
                ref={(el) => { gridBtnRef.current = el; setGridAnchor(el) }}
                onClick={(e) => { e.stopPropagation(); setGridMenu(g => (g + 1) % 5) }}>
          <Grid2x2 size={12.5} /> 宫格切分
          <ChevronDown size={11} className="opacity-55" />
        </button>
        <span className="ml-auto flex items-center gap-0.5">
          {/* ⚠️ 原来这里还有一个「替换图片」图标按钮 —— 已删除（用户 2026-10-21
              「取消可切换出现两个图片」）：换图现在只在主栏第一位那一个入口。*/}
          <button className="itb-icon" title="锁定宽高比（即将上线）"
                  onClick={(e) => { e.stopPropagation(); notReady('锁定宽高比') }}>
            <Lock size={13} />
          </button>
          <button className="itb-icon" title="下载"
                  onClick={(e) => {
                    e.stopPropagation()
                    if (!fileId) return
                    const a = document.createElement('a')
                    a.href = fileRaw(fileId)
                    a.download = name || 'image.png'
                    a.click()
                  }}><Download size={13} /></button>
          <button className="itb-icon" title="预览"
                  onClick={(e) => { e.stopPropagation(); setImgFs(true) }}><Maximize2 size={13} /></button>
        </span>
      </div>)}
      {/* 宫格切分子菜单：挂到 body（功能条 overflow-x:auto 会裁掉 absolute 子元素），
          fixed + 按按钮锚点定位，画布缩放/滚动都不影响 */}
      {gridMenu > 0 && createPortal(
        <div className="img-submenu nodrag nowheel" data-nodrag style={gridPos}
             onClick={(e) => e.stopPropagation()}
             onWheel={(e) => e.stopPropagation()}>
          {[2, 3, 4, 5].map((n) => (
            <button key={n} className="img-submenu-item"
                    title={`切成 ${n}×${n} = ${n * n} 张`}
                    onClick={(e) => { e.stopPropagation(); doGridSplit(n) }}>
              <Grid2x2 size={11} /> {n}×{n}
              <span className="img-submenu-count">{n * n}</span>
            </button>
          ))}
        </div>,
        document.body,
      )}
      {/* 多角度 3D 面板：贴在节点下方并跟随节点移动（BeefTV 同款），
          absolute 挂在节点内，不受功能条 overflow 影响 */}
      {angleOpen && fileId && (
        <AnglePanel imageSrc={fileRaw(fileId)}
                    onClose={() => setAngleOpen(false)}
                    onConfirm={applyAngle} />
      )}
      {/* 标题（文本描述）在功能条下方，右侧显示原图尺寸。
          ⚠️ 右上角那颗「上传 / AI 生成图片」按钮已删除（用户要求）。
             但它同时是**有图片节点的唯一输入框入口**（下面 composer 的条件带
             `&& !fileId && !history.length`，有图时不显示）—— 直接删会丢功能。
             所以：① 下方 composer 改成选中即显示（与视频节点一致）；
             ② 保留**双击标题栏**打开。 */}
      {/* ⚠️ 标题双击 = **重命名**（用户 2026-10-25：「将双击标题打开生成面板去掉，
          直接改成重命名」）。`name` 就是 d.title，改完立刻回显。 */}
      <div className="node-title">
        <ImageIcon size={12} className="shrink-0" />
        {/* ⚠️ 这里传 **d.title** 而不是本地 `name` 状态 ——
            EditableNodeTitle 是把新名字写进 data.title 的，读本地 state 会显示旧值
            （实测「改完名标题不变」）。`commitFile` 上传/生成时本来就会写 title，
            所以两者内容一致，不会丢上传文件名。 */}
        <EditableNodeTitle id={id} title={d.title}
                           fallback={<>图片节点 {typeIdx}</>} />
        {/* 分类：人物 / 场景 / 道具（影响一键整理的分行），点一下循环切换 */}
        <button data-nodrag
                className="node-title-dim ml-auto shrink-0 cursor-pointer rounded px-1 py-px transition hover:bg-[var(--c-hover)] hover:text-[var(--c-fg-2)]"
                title="素材分类：人物 / 场景 / 道具（决定一键整理时它排在哪一行）"
                onClick={(e) => { e.stopPropagation(); cycleImgRole() }}>
          {IMG_ROLE_LABEL[imgRole] || '未分类'}
        </button>
        <span className="node-title-dim shrink-0 whitespace-nowrap">
          {imgDim ? `${imgDim.w} × ${imgDim.h}` : ''}
        </span>
        {/* ⚠️ 右上角那颗「上传 / AI 生成图片」按钮已删除（用户要求）。
             但它同时是**有图片节点的唯一输入框入口**（下面 composer 的条件带
             `&& !fileId && !history.length`，有图时不显示）—— 直接删会丢功能。
             所以：① 下方 composer 条件去掉 `!fileId && !history.length`，
             选中即显示（与视频节点一致）；② 保留**双击标题栏**打开。 */}
      </div>
      <div className="node-body">
        {fileId ? (
          <div className="node-media group relative">
            <img src={fileRaw(fileId)} alt={name} draggable={false}
                 /* object-contain：完整展示不裁切。
                    框的比例必须**和图片本身一致**，否则 object-contain 一定会在框里留黑边：
                      · 用户选过比例（AI 生成）→ 用所选比例，节点框架也是按它算的；
                      · 上传 / 外部写入的图   → 用原图真实比例（fitRatio）。
                    以前这里一律用「所选比例」（新建节点时是默认的 16:9），
                    于是任何非 16:9 的图都左右留空，竖图甚至各空掉 1/3 ——
                    用户看到的正是「图片和节点完全不对齐」。 */
                 className="block w-full object-contain"
                 style={{ aspectRatio: (sizedByRatio ? ratio : (fitRatio || ratio)).replace(':', ' / ') }}
                 onLoad={(e) => {
                   const w = e.currentTarget.naturalWidth, h = e.currentTarget.naturalHeight
                   setImgDim({ w, h })
                   if (!(w > 0 && h > 0)) return
                   setFitRatio(`${w} / ${h}`)
                   // 尺寸由所选比例决定时（AI 生成，meta.sizedByRatio）绝不动节点框架，
                   // 否则会把用户选的 9:21 覆盖回固定高度 320 的横图框。
                   if (sizedByRatio) return
                   /* 上传的图片：按原图比例自适应。宽度沿用「媒体区高度 320」的算法（夹在 [200,640]），
                      但**高度必须一起写**：只给宽度的话卡片会一直保持 minHeight 320，
                      图片下面空出一大条（就是截图里那截空卡）。
                      高度取「图片框高度」= 宽度 / 原图比例，卡片正好包住图片，不留空。 */
                   /* ⚠️ 基准高 350（LibTV 实测：图片节点高度固定 350，宽度按图片比例）*/
                   const GRID_H = 350, MIN_W = 200, MAX_W = 700
                   const dispW = Math.round(Math.min(MAX_W, Math.max(MIN_W, GRID_H * (w / h))))
                   const dispH = Math.round(dispW / (w / h))
                   rf.setNodes((nds: any[]) => nds.map((n) =>
                     n.id === id ? { ...n, data: { ...n.data, width: dispW, height: dispH } } : n))
                 }} />
            {/* ⚠️ 右上角那颗魔法棒按钮已删除（用户 2026-10-22 截图红框：
               「图片节点删除掉红色框框选的图形按钮」=「查看 / 调整生成参数」那颗）。
               之前整片透明覆盖层挡播放器才改成小按钮的，现在不需要这个入口了；
               生成参数仍可从下方 composer 进入。 */}
          </div>
        ) : (
          /* 空态：只有点「上传图片」才会弹出文件选择；「生成图」走 AI 生图 */
          <div className="node-empty items-stretch">
            <div className="mx-auto"><ImageIcon size={56} strokeWidth={2.5} /></div>
            {/* ⚠️⚠️ **有参考图时隐藏「尝试：」入口**（用户 2026-10-22：
                「图片节点存在参考图替换成这个样式」= 只剩居中的图片图标）。
                照文本节点同一套做法。
                ⚠️⚠️ 判据必须用 **`upstreamRefs`（连线上来的参考图）**，不能只用 `refImages`
                （面板里挑的那份）—— 实测用户截图里「参考图 (2)」是**连线上来的**，
                `refImages` 是空的，导致「尝试：」没被隐藏（第一版就踩了这个）。 */}
            {(upstreamRefs.length === 0 && refImages.length === 0) && (
            <div className="w-full">
              <div className="try-title">尝试:</div>
              <button className="try-item" onClick={(e) => { e.stopPropagation(); inputRef.current?.click() }}>
                {busy ? <Loader2 size={14} className="shrink-0 animate-spin" /> : <Upload size={14} className="shrink-0" />}
                上传图片
              </button>
              <button className="try-item" onClick={(e) => { e.stopPropagation(); openGen() }}>
                <Sparkle size={14} className="shrink-0" /> 生成图
              </button>
            </div>
            )}
          </div>
        )}
        <input ref={inputRef} type="file" accept="image/*" hidden
               onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        <input ref={refInputRef} type="file" accept="image/*" hidden
               onChange={(e) => {
                 const f = e.target.files?.[0]
                 if (f) addRefImage(f)
                 e.target.value = ''
               }} />
        {/* 生成中遮罩：LibTV 形态（卡片正中「生成中 XX%」） */}
        {/* ⚠️⚠️ 判据要带上 `pendingTask`（用户 2026-10-19：「图片节点点击生成
             直接生成图片，没必要加载一会再开始提示生成中 N%」）：
             原来只看 `genBusy` —— 而 `generate()` 的 finally 里
             `setGenBusy(false)`，POST **一返回就关**（watchTask 刚启动、还在飞），
             于是浮层「闪一下就没了」，隔一两秒才重新出现、才开始报百分比。
             ✅ `pendingTask` 覆盖整个后台生成期（拿到 fileId 或失败才清），
             配合 genBusy/genSubmitting 补上提交空窗期 → 从点下那一瞬就一直在显示。 */}
        {(genBusy || genSubmitting || !!pendingTask) && (
          <GenOverlay pct={imgPct} stage="生成中" startAt={genStart} />
        )}
        {okMsg && (
          <div className="nodrag nowheel mt-1.5 rounded-md bg-[var(--c-info-bg)] px-2 py-1 text-[11px] text-[var(--c-accent-text)]">
            {okMsg}
          </div>
        )}
        {/* ⚠️ 2026-10-21 用户：「这个功能删除掉」。
           原来这里有一排**历史图片缩略图**（`history.length > 1` 时出现），
           点任意一张就把主图切过去 → 节点下方出现「两张图片来回切换」，
           和上方功能条主栏的「替换图片」语义重叠、也让人分不清当前主图是哪张。
           ✅ 已整块删除。历史记录本身**仍然保留**在 `data.meta.imageHistory`
           （`history` 仍用于「是否算有图」的判断），只是不再提供手动切换的入口；
           换图统一走功能条第一位的「替换图片」。*/}
      </div>

      {/* 下方跟随式 composer。
          ⚠️ 用户 2026-10-18：**已经有图片的节点不要再把输入框摊在下面**
              （截图里它整块盖住了节点底部），与视频节点保持一致：
                · 有内容（fileId 或 history 里有图）→ 选中时**不显示**，
                  需要时**双击标题栏**临时叫出（genOpen），放大提示词时也保持；
                · 空节点 → 选中即显示（那是它唯一的入口）。
          ⚠️ 这里不需要为了避免撑高而加条件 —— 撑高的根因是 CSS 里
             `.node-composer` 丢了 `position:absolute`，已在 index.css 修回。 */}
      {(genOpen || promptExpanded || (selected && !fileId && history.length === 0)) && (
        <div ref={pickAnchorRef}
             className={`node-composer nodrag nowheel${
               paramMenu || modelMenu || hoverRef || textHover || refPickOpen ? ' composer-noclip' : ''
             }`} onDoubleClick={(e) => e.stopPropagation()}>
          {/* LibTV 图5：输入区上方一排胶囊 —— +参考 / 标记 / 风格 */}
          <div className="mb-2 flex items-center gap-1.5">
            <button className="cap-pill" onClick={(e) => { e.stopPropagation(); refInputRef.current?.click() }}>
              <Plus size={12} /> 参考
            </button>
            <button className="cap-pill" title="标记（即将上线）"
                    onClick={(e) => { e.stopPropagation(); notReady('标记') }}>
              <Tag size={12} /> 标记
            </button>
            <button className="cap-pill" title="风格（即将上线）"
                    onClick={(e) => { e.stopPropagation(); notReady('风格') }}>
              <Palette size={12} /> 风格
            </button>
            {/* ⚠️ 无图时 = **放大编辑**（原输入框内小按钮的功能）；有图时 = 全屏预览。 */}
            <button className="composer-expand inline"
                    title={fileId ? '放大查看' : '放大编辑'}
                    onClick={(e) => {
                      e.stopPropagation()
                      if (fileId) setImgFs(true)
                      else setExpandSignal((n) => n + 1)
                    }}>
              <Maximize2 size={13} />
            </button>
          </div>
          {/* ⚠️ 这里**不再**额外渲染一排缩略图（用户 2026-10-22：
             「图片节点出现了两个缩略图」）。
             下面本来就有两段 ref-row（上游参考图 / 手动参考图），我今天又加了一段
             纯展示的 RefThumbStrip → **同一张图被画了两遍**。
             ✅ 已删掉多余的那段，并把两段**合并成一行**（上游 + 手动同排，两个功能都保留）。 */}
          {/* 参考图缩略图（LibTV 图2：胶囊行下面就是带序号的缩略图）。
              名称/加图/移除/排序在底栏「全能参考」面板里做，这里只做「看得见 + 悬停放大」。 */}
          {/* 上游连线过来的图片节点：**默认直接当参考图**（对齐 LibTV「连线即引用」）。
              ⚠️ 这块之前被误删过 —— 症状是「图片节点连接参考图没有任何反应」：
              生成逻辑还在（refsToSend 仍会带上），只是界面上不显示任何缩略图。 */}
          {/* 只有连线上来的**文本节点**、没有任何图片参考时，也要有这一行（胶囊 + 预览） */}
          {orderedRefs.length === 0 && upstreamRefs.length === 0 && connectedTexts.length > 0 && (
            <div className="ref-row" data-ref-rows ref={refRowRef}>
              <div className="ref-track">{textChips}</div>
              <span className="ref-hint">文本 ({connectedTexts.length})</span>
              {textHover && (
                <span className={`ref-zoom ref-zoom-text${refZoomDir === 'down' ? ' ref-zoom-down' : ''}`}
                      style={{ left: Math.max(0, textHover.x - 4) }}>
                  <span className="ref-text-box">
                    {String(connectedTexts.find((t) => t.id === textHover.id)?.data.content || '')
                      .slice(0, 800) || '（这个文本节点还没有内容）'}
                  </span>
                </span>
              )}
            </div>
          )}
          {/* ⚠️⚠️ **上游参考图 + 手动参考图合并成一行，并按 fid 去重**
               （用户 2026-10-22：「一张参考图图片节点出现两个略缩图」）。
             · 同一张图既是连线来的、又是手动加的 → 之前两段各画一遍 → 出现两个；
               现在 `mergedRefs` 按 fid 去重，**只画一次**。
             · 同一 fid 两边都有时**按手动素材处理**（用户确认）→ 删除按钮删素材。
             · 每个缩略图两个角标（用户 2026-10-22）：
               **右下角 @** → 在提示词里指定这个参考；
               **右上角 ×** → 连线来的断开连线、自己上传的直接删素材。 */}
          {mergedRefs.length > 0 && (
            <div className="ref-row" data-ref-rows ref={refRowRef}>
              <div className="ref-track">
                {mergedRefs.map(({ fid, manual }, i) => (
                  <span key={fid} className="ref-chip" data-fid={fid}
                        data-dragging={imgDrag.dragId === fid || undefined}
                        title={manual
                          ? `${nameOfRef(fid)}｜点击设为主参考图，拖动可排序`
                          : `上游参考图 ${i + 1}｜双击聚焦该图片节点`}
                        onMouseEnter={(e) => setHoverRef({ fid, x: (e.currentTarget as HTMLElement).offsetLeft })}
                        onMouseLeave={() => setHoverRef(null)}
                        onPointerDown={imgDrag.onRowDown(fid)}
                        onPointerMove={imgDrag.onRowMove}
                        onPointerUp={imgDrag.onRowUp}
                        onPointerCancel={imgDrag.onRowUp}
                        onDoubleClick={(e) => {
                          if (manual) return
                          e.stopPropagation()
                          const nid = upstreamNodeOf(fid)
                          if (nid) {
                            window.dispatchEvent(new CustomEvent('canvas:focus-node', { detail: { id: nid } }))
                          }
                        }}>
                    <RefThumb fid={fid} alt={`参考图${i + 1}`}
                              onClick={() => manual && saveRefs(refImages, fid)} />
                    <RefChipCornerBtns
                      onAt={() => appendRefToken(fid, mergedRefs.map((m) => m.fid))}
                      onDelete={() => {
                        /* ⚠️ **删除后必须清掉悬停状态**（用户 2026-10-22：
                           「删除掉缩略图后重新连线略缩图会卡在那里」）。
                           缩略图上悬停会出现一层放大预览（`.ref-zoom`，绝对定位在
                           `hoverRef.x`），删掉缩略图时 `hoverRef` 还留着 →
                           预览层永远停在原处，看着像"缩略图卡住"。 */
                        setHoverRef(null)
                        if (!manual) { cutUpstreamEdge(fid); return }
                        removeRefImage(fid)
                        /* ⚠️ 这张图**同时**是上游连线来的 → 只删手动身份的话，
                           它会以「上游参考」的身份继续显示 → 用户点了像没删掉。
                           ✅ 一起把那条连线也断掉 → 彻底移除（用户 2026-10-22）。 */
                        const src = upstreamRefNodes.find((im) => (im.data as WorkbenchNodeData).fileId === fid)
                        if (src) {
                          const e = rf.getEdges().find((x) => x.source === src.id && x.target === id)
                          if (e) window.dispatchEvent(new CustomEvent(CUT_EDGE_EVENT, { detail: { id: e.id } }))
                        }
                      }}
                      delTitle={manual ? '删除这个素材' : '断开与上游节点的连线'} />
                  </span>
                ))}
                {textChips}
              </div>
              {/* ⚠️ **预览层必须跟着数据走**：只有该 fid 还在参考列表里才显示。
                  否则「删掉缩略图 / 断线」后 hoverRef 还留着 → 预览永远停在原处，
                  看着像「缩略图卡在那里」（用户 2026-10-22）。 */}
              {hoverRef && mergedRefs.some((m) => m.fid === hoverRef.fid) && (
                <span className={`ref-zoom${refZoomDir === 'down' ? ' ref-zoom-down' : ''}`}
                      style={{ left: Math.max(0, hoverRef.x - 4) }}>
                  <img src={fileRaw(hoverRef.fid)} alt="" draggable={false} />
                </span>
              )}
              {/* ⚠️ 用户 2026-10-18：这里原来只写「参考图 (N)」，把**文本数量整个吞掉**了。
                  口径统一：图片在前、文本在后，有几个写几个。 */}
              {/* ⚠️ 同样删掉「参考图 (N)」计数（用户 2026-10-22），只在有文本参考时显示文本计数。 */}
              {connectedTexts.length > 0 && (
                <span className="ref-hint">文本 ({connectedTexts.length})</span>
              )}
              {textHover && (
                <span className={`ref-zoom ref-zoom-text${refZoomDir === 'down' ? ' ref-zoom-down' : ''}`}
                      style={{ left: Math.max(0, textHover.x - 4) }}>
                  <span className="ref-text-box">
                    {String(connectedTexts.find((t) => t.id === textHover.id)?.data.content || '')
                      .slice(0, 800) || '（这个文本节点还没有内容）'}
                  </span>
                </span>
              )}
            </div>
          )}

          {/* LibTV「全能参考」面板：胶囊或打 @ 打开。⚠️ 这块之前被误删过
              （删旧缩略图块时连带删了），导致图片节点「读取不到参考图」。 */}
          {refPickOpen && refPickAnchor && (
            <RefPicker anchor={refPickAnchor} onClose={() => setRefPickOpen(false)}
                       /* 「已引用」要和缩略图行显示的一致：没有手动参考图时
                          展示**上游连线过来的**那些（用户报「输入 @ 没有任何可指定的图片」）。
                          ⚠️ 展示和 onInsert 必须同源（都用 effRefs）——
                          否则「面板里看得见、点下去没反应」。 */
                       refs={effRefs}
                       activeId={activeRef}
                       onInsert={(fid) => { appendRefToken(fid, effRefs); setRefPickOpen(false) }}
                       onRemove={(fid) => {
                         if (isUpstreamRef(fid)) {
                           (window as unknown as { flashToast?: (m: string) => void })
                             .flashToast?.('这张参考图来自连线，请删掉连线再移除')
                           return
                         }
                         removeRefImage(fid)
                       }}
                       /* 连线来的参考图跟着连线走，不能在这里改顺序（视频节点同此约定） */
                       onReorder={(from, to) => (
                         isUpstreamRef(from) || isUpstreamRef(to) ? false : commitRefOrder(from, to))}
                       onPickAsset={addRefById}
                       texts={nodes.filter((n) => n.type === 'text')
                         .map((n) => ({ id: n.id, name: (n.data as WorkbenchNodeData).title || '文本节点' }))}
                       onUseText={(nodeId) => window.dispatchEvent(new CustomEvent('canvas:connect', {
                         detail: { fromId: nodeId, toId: id },
                       }))} />
          )}
          <MentionEditor
            value={prompt}
            onChange={setPrompt}
            placeholder="可直接文字生图，或上传图片输入文字指令对图片进行编辑，"
            rows={3}
            onMention={() => setRefPickOpen(true)}
            onMentionClose={() => setRefPickOpen(false)}
            handleRef={imgPrompt}
            onExpandChange={setPromptExpanded}
            expandSignal={expandSignal}
            closeSignal={closeSignal}
            /* ⚠️ 放大浮层底部参数栏（与视频节点同一套外观，1:1 复刻 LibTV） */
            overlayBottom={<>
              <button className="composer-pill shrink-0" title="当前模型（在节点里可切换）">
                {imgModelLabel(imgModel)}
                <ChevronDown size={11} className="opacity-50" />
              </button>
              <span className="foot-divider" />
              <button className="composer-pill shrink-0" title="参数（在节点里可调整）">
                {ratio} · {clarity}
                <ChevronDown size={11} className="opacity-50" />
              </button>
              <span className="ml-auto" />
              <span className="pe-stat" title="提示词字数">{prompt.length} 字</span>
              <button className="composer-send ml-1" title="开始生成"
                      onClick={(e) => {
                        e.stopPropagation()
                        generate()
                        setCloseSignal((n) => n + 1)
                      }}
                      disabled={busy}>
                {busy ? <Loader2 size={14} className="animate-spin" /> : '↑'}
              </button>
            </>}
            onUnbindToken={(t) => {
              const fid = effRefs[t.n - 1]
              if (!fid) return
              if (isUpstreamRef(fid)) {
                (window as unknown as { flashToast?: (m: string) => void })
                  .flashToast?.('这张参考图来自连线，请删掉连线再移除')
                return
              }
              removeRefImage(fid, false)
            }}
            mentionOptions={effRefs.map((fid, i) => ({
              id: fid,
              label: `图片${i + 1}`,
              thumb: fileRaw(fid),
              color: ['#f59e0b', '#3b82f6', '#10b981', '#ef4444', '#8b5cf6', '#ec4899'][i % 6],
            }))}
          />
          {/* ⚠️ 用户 2026-10-18：这里原来有一行「已自动读取 N 个文本节点作为提示词」，
              已删除 —— 文本节点本来就以胶囊形式出现在上面的参考行里，
              再挂一条蓝底提示条是重复信息。 */}
          {/* 底行 1:1 对齐 LibTV 图5：
              左「模型胶囊 ⌄」│ 合体参数胶囊「比例 · 画质 · 2K · 张数 ⌄」│ 右侧图标组 ↑ */}
          <div className="composer-foot">
            {/* 生图模型胶囊（LibTV 左下角）：点击展开带说明与耗时的列表面板
                模型名文字已恢复（用户要求「恢复模型文字」）。 */}
            <div className="relative shrink-0">
              <button className="composer-pill model-capsule cursor-pointer"
                      title="选择生图模型"
                      onClick={(e) => { e.stopPropagation(); setParamMenu(false); setModelMenu(!modelMenu) }}>
                <Sparkles size={13} />
                {/* ⚠️ 外接模型（custom:<id>）也要显示**设置里配的名字**，
                    原来这里直接把 id 当名字显示成「custom:18dadbb00c63」（用户报「乱码」）。 */}
                <span>{imgModelLabel(imgModel)}</span>
                <ChevronDown size={11} className="opacity-60" />
              </button>
              {/* ⚠️ 用户 2026-10-21：「我上一次使用的是外接模型，这次依旧没推荐外接模型」。
                  原来只有**生成成功**才 markModelUsed → 选了但没成功（或取消了）
                  就等于"没用过"，推荐自然回落到默认。
                  ✅ 选中的那一刻就记一次"用过"。 */}
              {modelMenu && (
                <ModelPicker value={imgModel}
                             onChange={(v) => { setImgModel(v); markModelUsed(v); imgPickedRef.current = true }}
                             onClose={() => setModelMenu(false)} />
              )}
            </div>
            {/* ⚠️ 2026-10-21 用户要求：图片节点**去掉**「全能参考」胶囊，
                底栏只留「模型 │ 比例·画质·清晰度·张数 │ 图标组」，与 LibTV 一致。
                参考图仍然可以从画布连线、或输入框里打 @ 添加。 */}
            <span className="foot-divider" />
            {/* 参数胶囊：点击向上展开 LibTV 的完整参数面板（五组参数全可选） */}
            <div className="relative">
              <button className="composer-pill param-capsule shrink-0 cursor-pointer"
                      title="画面参数（画质 / 清晰度 / 背景 / 比例 / 数量）"
                      onClick={(e) => { e.stopPropagation(); setModelMenu(false); setParamMenu(!paramMenu) }}>
                {ratio} · {quality} · {clarity} · {genCount}张
                <ChevronDown size={11} className="opacity-60" />
              </button>
              {paramMenu && (
                <ParamPanel
                  quality={quality} setQuality={setQuality}
                  clarity={clarity} setClarity={setClarity}
                  bgMode={bgMode} setBgMode={setBgMode}
                  ratio={ratio} setRatio={applyRatio}
                  genCount={genCount} setGenCount={setGenCount}
                  onClose={() => setParamMenu(false)} />
              )}
            </div>
            <div className="ml-auto flex items-center gap-1">
              <button className="composer-mini" title="翻译（即将上线）"
                      onClick={(e) => { e.stopPropagation(); notReady('翻译') }}>
                <Languages size={13} />
              </button>
              <button className="composer-mini" title="生成参数（即将上线）"
                      onClick={(e) => { e.stopPropagation(); notReady('生成参数') }}>
                <SlidersHorizontal size={13} />
              </button>
              {/* ⚠️ 任务在跑时也禁用（`pendingTask` 是「后台真的在生成」的信号，
                   `genBusy` 只覆盖 POST 还没回来的那段）→ 防重复提交双扣额度。 */}
              <button className="composer-send shrink-0 !flex-none" title="生成图片（豆包 Seedream）"
                      onClick={(e) => { e.stopPropagation(); generate() }}
                      disabled={genBusy || !!pendingTask}>
                {genBusy || !!pendingTask ? <Loader2 size={13} className="animate-spin" /> : '↑'}
              </button>
            </div>
          </div>
          {err && <div className="mt-1.5 rounded-md bg-[var(--c-danger-bg)] px-2 py-1 text-[11px] text-[var(--c-danger)]">{err}</div>}
        </div>
      )}
      <PortHandle nodeId={id} type="source" />

      {/* 图片全屏查看（LibTV 工具条最右的 ⤢） */}
      {imgFs && fileId && createPortal(
        <div className="fs-mask" onMouseDown={(e) => { if (e.target === e.currentTarget) setImgFs(false) }}>
          <div className="fs-img-panel">
            <img src={fileRaw(fileId)} alt={name} className="max-h-full max-w-full object-contain" />
            <button className="fs-close-img" title="关闭"
                    onClick={() => setImgFs(false)}>✕</button>
            <span className="fs-img-cap">{name}{imgDim ? ` · ${imgDim.w}×${imgDim.h}` : ''}</span>
          </div>
        </div>,
        document.body,
      )}
    </div>
  )
}

/** 音频节点：上传 / 播放 */
export function AudioNode({ id, data }: NodeProps) {
  const d = data as unknown as WorkbenchNodeData
  const nodes = useNodes()
  const typeIdx = nodes.filter((n) => n.type === 'audio')
    .findIndex((n) => n.id === id) + 1
  const inputRef = useRef<HTMLInputElement>(null)
  const [fileId, setFileId] = useState(d.fileId || '')
  const [name, setName] = useState(d.title || '')
  const [busy, setBusy] = useState(false)
  // ── AI 语音合成（外接模型的 audio 能力）──
  const [ttsOpen, setTtsOpen] = useState(false)
  const [ttsText, setTtsText] = useState('')
  const ttsTaRef = useRef<HTMLTextAreaElement | null>(null)
  useAutoGrow(ttsText, ttsTaRef, 3)   // 提示词框跟着内容长高、向下延伸
  const [ttsModels, setTtsModels] = useState<{ id: string; name: string; model: string }[]>([])
  const [ttsModel, setTtsModel] = useState('')
  const [ttsVoice, setTtsVoice] = useState('alloy')
  const [ttsBusy, setTtsBusy] = useState(false)
  const [ttsErr, setTtsErr] = useState('')
  useEffect(() => {
    if (!ttsOpen || ttsModels.length) return
    api.get('/api/custom-models')
      .then((r: any) => {
        const list = (r.models || []).filter((m: any) => m.kind === 'audio')
        setTtsModels(list)
        if (list.length) {
          // 同样按使用频率推荐；无历史才取列表第一个
          setTtsModel((cur) => cur || recommendModel(
            list.map((m: any) => `custom:${m.id}`), `custom:${list[0].id}`))
        }
      })
      .catch(() => setTtsModels([]))
  }, [ttsOpen, ttsModels.length])

  /* 重入锁（理由同图片/视频节点）：不依赖按钮 disabled */
  const ttsLockRef = useRef(false)

  const runTTS = async () => {
    if (ttsLockRef.current) return
    const text = ttsText.trim()
    if (!text) { setTtsErr('请填写要朗读的文本'); return }
    if (!ttsModel) { setTtsErr('没有可用的音频模型，请到设置里导入一个 TTS 模型'); return }
    ttsLockRef.current = true
    setTtsBusy(true); setTtsErr('')
    let metaNow: Record<string, unknown> = {}
    try {
      /* 幂等键写进节点 meta（刷新不丢）；结果未知时复用同一个 key */
      const curMeta = ((data?.meta ?? {}) as Record<string, unknown>)
      const { opId } = resolveClientOperation(id, 'a', curMeta)
      metaNow = writeSubmitMeta(id, curMeta, {
        [SUBMIT_META.opId]: opId,
        [SUBMIT_META.state]: 'submitting',
      })
      const r = await api.post('/api/custom-models/generate-audio', {
        model: ttsModel, text, voice: ttsVoice, response_format: 'mp3',
        canvas_id: canvasId(), source_node_id: id,
        client_op_id: opId,
      })
      // 已受理 → 清掉 op id（下次点击才是新任务）
      metaNow = writeSubmitMeta(id, metaNow, {
        [SUBMIT_META.opId]: undefined,
        [SUBMIT_META.state]: 'accepted',
      })
      markModelUsed(ttsModel)   // 成功才计：下次新建优先用同一个
      setFileId(r.file_id); setName(r.name)
      window.dispatchEvent(new CustomEvent('node:update', {
        detail: { id, patch: { fileId: r.file_id, title: r.name } },
      }))
      setTtsOpen(false); setTtsText('')
    } catch (e) {
      const raw = String((e as Error).message || e)
      if (submissionAcceptanceUnknown(e)) {
        // 结果未知 → 保留 op id，重试复用同一个提交，不会重复计费
        writeSubmitMeta(id, metaNow, { [SUBMIT_META.state]: 'unknown' })
        setTtsErr(`${raw} · ${UNKNOWN_HINT}`)
      } else {
        // 明确被拒 → 清掉 op id，允许以新提交重来
        writeSubmitMeta(id, metaNow, {
          [SUBMIT_META.opId]: undefined,
          [SUBMIT_META.state]: 'rejected',
        })
        setTtsErr(raw)
      }
    }
    finally { ttsLockRef.current = false; setTtsBusy(false) }
  }

  const upload = async (f: File) => {
    setBusy(true)
    try {
      const r = await api.upload(f, 'audio')
      setFileId(r.id); setName(r.name)
      window.dispatchEvent(new CustomEvent('node:update', { detail: { id, patch: { fileId: r.id, title: r.name } } }))
    } catch (e) { alert(`上传失败：${(e as Error).message}`) }
    finally { setBusy(false) }
  }

  return (
    <div className="canvas-node" style={{ width: d.width || 320, minHeight: d.height || 320 }}
         /* ⚠️⚠️ **双击节点空白处 → 聚焦并居中**（用户 2026-10-25：
            「文本/音频/脚本节点双击无法居中聚焦」；图片 / 视频节点本来就有）。
            ⚠️ 双击**媒体 / 按钮 / 输入框 / 标题栏**时不触发 —— 它们各有自己的行为。 */
         onDoubleClick={(e) => {
           if (!canFocusOnDblClick(e.target as HTMLElement)) return
           e.stopPropagation()
           window.dispatchEvent(new CustomEvent('canvas:focus-node', { detail: { id } }))
         }}>
      {/* 默认端口（无 id）：老连线挂它上面，不能删 */}
      <PortHandle nodeId={id} type="target" />
      {/* 标题悬浮在卡片上方（对齐 LibTV） */}
      <div className="node-title">
        <Music size={12} className="shrink-0" />
        {/* 同图片节点：标题与 name 相同时不重复显示 */}
        <EditableNodeTitle id={id} title={d.title}
                           fallback={<>
                             音频节点 {typeIdx}
                             {name && !name.includes('音频节点') ? ` · ${name.slice(0, 12)}` : ''}
                           </>} />
        {/* ⚠️ 用户 2026-10-20：删掉右上角那个「AI 文字转语音」图形按钮。
             文字转语音面板改由下方 composer 里的入口触发。 */}
      </div>

      {/* 文字转语音面板 */}
      {ttsOpen && (
        <div className="node-composer nodrag nowheel"
             onDoubleClick={(e) => e.stopPropagation()}>
          <textarea
            ref={ttsTaRef}
            value={ttsText}
            onChange={(e) => setTtsText(e.target.value)}
            placeholder="输入要朗读的文本，例如：你好，欢迎来到无限画布工作台。"
            rows={3}
            className="nodrag nowheel ag-ta w-full resize-none bg-transparent text-[12px] leading-6 outline-none"
          />
          <div className="mt-1.5 flex items-center gap-1.5">
            {ttsModels.length > 0 ? (
              <select className="composer-pill cursor-pointer" value={ttsModel}
                      onChange={(e) => setTtsModel(e.target.value)} title="选择 TTS 模型">
                {ttsModels.map((m) => (
                  <option key={m.id} value={`custom:${m.id}`}>{m.name || m.model}</option>
                ))}
              </select>
            ) : (
              <span className="text-[10.5px] text-[var(--c-fg-5)]">
                暂无音频模型，请到设置 → 模型与账号添加（kind 选「对话」以外的类型）
              </span>
            )}
            <span className="foot-divider" />
            <select className="composer-pill cursor-pointer" value={ttsVoice}
                    onChange={(e) => setTtsVoice(e.target.value)} title="音色">
              {['alloy', 'nova', 'shimmer', 'echo', 'fable', 'onyx'].map((v) => (
                <option key={v} value={v}>{v}</option>
              ))}
            </select>
            <div className="flex-1" />
            <button className="composer-send" title="生成语音" disabled={ttsBusy}
                    onClick={(e) => { e.stopPropagation(); runTTS() }}>
              {ttsBusy ? <Loader2 size={13} className="animate-spin" /> : '↑'}
            </button>
          </div>
          {ttsErr && (
            <p className="mt-1 text-[11px] text-[var(--c-danger)]">{ttsErr}</p>
          )}
        </div>
      )}
      <div className="node-body">
        {fileId ? (
          <div className="space-y-1.5">
            <audio src={fileRaw(fileId)} controls className="w-full" />
            <button className="text-[11px] text-[var(--c-fg-4)] hover:text-[var(--c-fg-2)]" onClick={() => inputRef.current?.click()}>
              更换音频
            </button>
          </div>
        ) : (
          <div className="node-empty items-stretch">
            <div className="mx-auto">{busy ? <Loader2 size={56} strokeWidth={2.5} className="animate-spin" /> : <Music size={56} strokeWidth={2.5} />}</div>
            <div className="w-full">
              <div className="try-title">尝试:</div>
              <button className="try-item" onClick={(e) => { e.stopPropagation(); inputRef.current?.click() }}>
                <Upload size={14} className="shrink-0" /> 上传音频
              </button>
              <button className="try-item" onClick={(e) => { e.stopPropagation(); setTtsOpen((v) => !v); setTtsErr('') }}>
                <Sparkles size={14} className="shrink-0" /> 文字转语音
              </button>
            </div>
          </div>
        )}
        <input ref={inputRef} type="file" accept="audio/*" hidden
               onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
      </div>
      <PortHandle nodeId={id} type="source" />
    </div>
  )
}

/* ════════════════════════════════════════════════════════════════════
   组容器 GroupNode（2026-10-17 新增）
   ────────────────────────────────────────────────────────────────────
   · 用 React Flow 的 **parentId 机制**实现：子节点 position 是**相对父节点**的坐标，
     父节点移动时 React Flow 自动带动全部子节点，相对位置天然不变、连线也不受影响。
   · **不折叠**：组只是一个背景容器，所有子节点照常渲染、可单独点选与拖动。
   · 支持多层嵌套：组节点本身也可以被塞进另一个组（它的 parentId 指向外层组）。
   · 交互：点外框 = 选中整组并整体拖动；点子节点 = 只选它自己。
   ════════════════════════════════════════════════════════════════════ */

const GROUP_COLORS = [
  { key: 'accent', var: 'var(--c-accent)' },
  { key: 'green', var: 'var(--c-ok)' },
  { key: 'purple', var: 'var(--c-info)' },
  { key: 'amber', var: 'var(--c-warn)' },
  { key: 'gray', var: 'var(--c-fg-4)' },
]

export function GroupNode({ id, data, selected }: NodeProps) {
  const d = data as unknown as {
    title?: string; colorKey?: string; childCount?: number
  }
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [colorOpen, setColorOpen] = useState(false)
  /* 默认底色 = 中性灰（用户 2026-10-17：组不要蓝色强调）；没有 colorKey 的老数据也走灰。 */
  const colorVar = (GROUP_COLORS.find((c) => c.key === (d.colorKey || 'gray')) || GROUP_COLORS[0]).var

  const commit = () => {
    setEditing(false)
    const t = draft.trim()
    if (t) window.dispatchEvent(new CustomEvent('group:rename', { detail: { id, title: t } }))
  }

  return (
    <div
      className={`group-node ${selected ? 'group-node-selected' : ''}`}
      style={{ ['--group-color' as string]: colorVar }}>
      {/* 标题条：双击改名；右侧小圆点换底色 */}
      {/* ⚠️⚠️ **标题栏去掉 `nodrag`**（用户 2026-10-22：「框选组拖动存在bug，
           有时候拖动会自动跳回刚拖动的位置」）。
         原来标题栏是 `nodrag` → **在标题栏按下拖不动组**，手一松组就回到原位，
         看起来就是「跳回刚拖动的位置」（实测该处拖动位移 = 0）。
         ✅ 标题栏整体改为**可拖动**；
            双击改名改挂在**标题文字**上（文字自己带 `nodrag`）——
            否则第一次 mousedown 就被 React Flow 的拖动接管，dblclick 永远不触发
            （实测：标题栏可拖后，双击改名输入框不再出现）。 */}
      <div className="group-node-head">
        {editing ? (
          <input
            autoFocus
            className="nodrag nowheel group-node-input"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={commit}
            onKeyDown={(e) => {
              e.stopPropagation()
              if (e.key === 'Enter') commit()
              if (e.key === 'Escape') setEditing(false)
            }}
            onPointerDown={(e) => e.stopPropagation()}
          />
        ) : (
          /* ⚠️ 标题文字自己带 `nodrag` + 双击改名：
             标题栏整体要能拖动组（否则按下去拖不动 → "跳回原位"），
             但双击改名必须保住 —— 靠文字这一小块 nodrag 来隔离。 */
          <span className="group-node-title nodrag"
                title="双击改名"
                onDoubleClick={(e) => {
                  e.stopPropagation()
                  setDraft(String(d.title || ''))
                  setEditing(true)
                }}>{d.title || '编组'}</span>
        )}
        {d.childCount != null && (
          <span className="group-node-count">{d.childCount}</span>
        )}
        <button
          className="group-node-dot"
          title="更换底色"
          onPointerDown={(e) => e.stopPropagation()}
          onClick={(e) => { e.stopPropagation(); setColorOpen((v) => !v) }}
        />
        {colorOpen && (
          <div className="group-node-swatches" onPointerDown={(e) => e.stopPropagation()}
               onClick={(e) => e.stopPropagation()}>
            {GROUP_COLORS.map((c) => (
              <button key={c.key} className="group-node-swatch" style={{ background: c.var }}
                      title={c.key}
                      onClick={() => {
                        window.dispatchEvent(new CustomEvent('group:color', { detail: { id, colorKey: c.key } }))
                        setColorOpen(false)
                      }} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

export const nodeTypes = {
  text: TextNode,
  image: ImageNode,
  video: VideoNode,
  audio: AudioNode,
  script: ScriptNode,
  'batch-table': BatchTableNode,
  group: GroupNode,
}



/* 生成遮罩（对齐 LibTV：卡片正中一个胶囊，显示「生成中 XX%」）。
   ⚠️ 不再支持取消（用户 2026-10-18）：豆包侧无法真正中断生成，
      取消只会让界面假装停了、账号余量照扣 —— 误导性按钮，已移除。 */
/* 生成遮罩（对齐 LibTV：卡片正中一个胶囊，显示「生成中 XX%」）。
   ⚠️ 「等你确认」时胶囊里会出现一个**「打开豆包网页端」**按钮
      （原来这里放的是「取消」，已按用户 2026-10-18 要求替换掉）——
      带参考图提交时豆包要先让用户确认参数，不点这个按钮任务就永远不会真正开始。 */
function GenOverlay({ pct, stage, startAt, onConfirm, confirmMsg, opening, onEditPrompt }:
{ pct: number; stage: string; startAt?: number
  /** 点「确定生成」→ **把确认语直接发给豆包**，任务正式开始生成。
   *  ⚠️ 用户 2026-10-24：「不需要打开豆包网页端并确认，
   *     只需要我们在画布里面自己点击按钮就可以发送信息了」。
   *  ⚠️ 必须是**用户主动点**才发（不是后台自动代填）——
   *     后台自动发消息会被豆包判人机验证、账号风控（后端 hub 的注释也写了这条）。 */
  onConfirm?: () => void
  /** 点击后的反馈文案（成功提示 / 失败原因） */
  confirmMsg?: string
  /** 正在打开中（按钮转圈 + 禁用） */
  opening?: boolean
  /** ⚠️ 传了这个 → 按**失败态**渲染：「生成失败」+「重新编写提示词」按钮，
   *  遮罩与胶囊和进行中**完全一致**（用户 2026-10-22）。 */
  onEditPrompt?: () => void }) {
  /* ⚠️ 必须显示「已等待多久」。进度封顶 96% 是故意的（等真实结果），
     如果旁边只有一个不会变的「96%」，用户看到的就是「卡住了」
     （实测 `agnes-image-2.5-flash` 真要 30~60s，而预估只有 12s，
      4 秒就冲到 96% 然后干等 → 用户报「卡在 96% 一点反应没有」）。 */
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    if (!startAt) { setElapsed(0); return }
    const upd = () => setElapsed(Math.floor((Date.now() - startAt) / 1000))
    upd()
    const t = window.setInterval(upd, 1000)
    return () => window.clearInterval(t)
  }, [startAt])
  const tip = pct <= 0
    ? stage                                   // 刚点、还没开始涨：只写「正在提交」，别写 0%
    : pct >= 96
      ? `${stage}（已等待 ${elapsed}s）`
      : `${stage} ${pct}%`
  return (
    <div className="group absolute inset-0 z-10 flex items-center justify-center rounded-[9px] bg-black/25 backdrop-blur-[1px]">
      <div className="flex flex-col items-center gap-1.5">
        {/* ⚠️ **失败态**（用户 2026-10-22：「失败，就显示生成失败四个字 + 重新编写提示词按钮
            **跟进行中的样式一致**」）
            → 复用**同一个遮罩 + 同一个胶囊**，只是不转圈、没有百分比，
              并多一个「重新编写提示词」按钮。 */}
        {onEditPrompt ? (
          <div className="flex items-center gap-2.5 rounded-lg border border-[var(--c-border)]
                          bg-[var(--c-node-bg)] px-3 py-1.5 text-[12px] text-[var(--c-fg)] shadow-[var(--sh-panel)]">
            <span>生成失败</span>
            <button type="button"
                    onClick={(e) => { e.stopPropagation(); onEditPrompt() }}
                    className="nodrag nowheel rounded-md border border-[var(--c-border)]
                               bg-[var(--c-surface)] px-2 py-0.5 text-[11px] text-[var(--c-fg-2)] transition hover:bg-[var(--c-hover)]">
              重新编写提示词
            </button>
          </div>
        ) : (
        <div className="flex items-center gap-2 rounded-lg border border-[var(--c-border)] bg-[var(--c-node-bg)] px-3 py-1.5 text-[12px] text-[var(--c-fg)] shadow-[var(--sh-panel)]">
          <Loader2 size={12} className="animate-spin text-[var(--c-accent)]" />
          <span className="tabular-nums">{tip}</span>
          {/* ⚠️⚠️ **「确定生成」按钮**（用户 2026-10-24）：
             豆包带参考图提交时会先回一张**参数确认卡**，必须有人把「确认」发回去，
             任务才会真正开始。
             原来的「打开豆包网页端」入口在 2026-10-21 被删了，
             而视频日志卡片那一侧的「生成」按钮又只在**非运行态**才出现
             → 任务处于 running（正等确认）时，**两边都没有入口**
             → 用户只能干等（用户报「无法给豆包发送确认信息」）。
             ✅ 现在在胶囊里给一个**确定生成**按钮：点了就把确认语发给豆包
                （调后端 confirm_params，用户主动点才发）。 */}
          {onConfirm && (
            <button type="button"
                    disabled={opening}
                    onClick={(e) => { e.stopPropagation(); onConfirm() }}
                    title="把确认发给豆包，任务正式开始生成"
                    /* 颜色用主题的「灰白底」token（用户 2026-10-24：
                       原来是强调蓝，要求在画布里跟整体外观一致）。
                       `--c-chip-on` 就是项目里现成的「开关打开时的灰白底」：
                         亮色 rgba(0,0,0,.07) / 深色 rgba(255,255,255,.13)
                       → 亮色是浅灰、深色是浮起来的浅灰，四种主题都成立。 */
                    className="nodrag nowheel rounded-md border border-[var(--c-border)]
                               bg-[var(--c-chip-on)] px-2 py-0.5 text-[11px] font-medium
                               text-[var(--c-fg)] transition hover:bg-[var(--c-hover)]
                               disabled:opacity-50">
              {opening ? '发送中…' : '确定生成'}
            </button>
          )}
        </div>
        )}
        {/* 点击后的明确反馈（用户 2026-10-18：「点击后有明确反馈」） */}
        {confirmMsg && (
          <div className="max-w-[320px] rounded-md bg-[var(--c-node-bg)]/95 px-2 py-1
                          text-[11px] leading-snug text-[var(--c-fg-2)] shadow-[var(--sh-panel)]">
            {confirmMsg}
          </div>
        )}
      </div>
    </div>
  )
}

/** 按耗时估算进度（豆包不返回进度）：封顶 96%，超过预计显示「生成中」不再计数 */
/* 生成进度估算（豆包接口不返回进度，按典型耗时推算，封顶 96%）。
 *
 * ⚠️ `frozen` + `frozenAt`：豆包要用户确认参数时会**卡住**（用户 2026-10-18）：
 *   那一刻豆包根本没在生成，进度条却还在按耗时往上爬 → 看着像在跑、其实在干等。
 *   ✅ 冻结：进入等待确认时**停住**在当前值；
 *      用户在豆包网页回复「开始生成」后 → 解冻，**从冻结处继续**涨（不重头来）。
 *
 * ⚠️ 解冻后不能直接用 `elapsed` 重算 —— 那会把等待确认的那段时间算进去，
 *    进度会「跳」一大截（实测等待 2 分钟 → 瞬间从 13% 跳到 96%）。
 *    所以要记住冻结时刻，计时只算「冻结前」+「冻结后」两段。
 */
function useGenPct(startAt: number, estimateSec: number, frozen = false) {
  const [nowTs, setNowTs] = useState(() => Date.now())
  /** 冻结开始的时刻（null = 没冻结） */
  const [frozenAt, setFrozenAt] = useState<number | null>(null)
  /** 上一次冻结时定格的值 */
  const [frozenPct, setFrozenPct] = useState(0)

  useEffect(() => {
    if (!startAt) return
    const t = window.setInterval(() => setNowTs(Date.now()), 400)
    return () => window.clearInterval(t)
  }, [startAt])

  /* 进入冻结 → 记下当前值与冻结时刻；解冻 → 把「冻结时长」累加进总冻结时长。
   * ⚠️ 为什么要累加而不是丢弃：解冻后进度必须**从冻结值继续**，
   *    不能把「等用户确认」那段时间算进生成耗时里
   *    （否则等待 2 分钟后进度会从 13% 瞬间跳到 96%）。 */
  const prevFrozen = useRef(frozen)
  const totalFrozen = useRef(0)     // 累计冻结了多少毫秒
  useEffect(() => {
    if (frozen && !prevFrozen.current) {
      const elapsed = Math.max(0, (Date.now() - startAt) / 1000)
      setFrozenPct(Math.min(96, Math.round((elapsed / Math.max(1, estimateSec)) * 100)))
      setFrozenAt(Date.now())
    } else if (!frozen && prevFrozen.current) {
      // 解冻：把这段冻结时长记入总账，之后的计时都扣掉它
      if (frozenAt) totalFrozen.current += Date.now() - frozenAt
      setFrozenAt(null)
    }
    prevFrozen.current = frozen
  }, [frozen, startAt, estimateSec, frozenAt])

  if (!startAt) return 0
  if (frozen) return frozenPct

  // 有效计时 = 真实经过时间 - 累计冻结时长
  const elapsed = Math.max(0, (nowTs - startAt - totalFrozen.current) / 1000)
  return Math.min(96, Math.round((elapsed / Math.max(1, estimateSec)) * 100))
}

/** 生成进度：豆包接口不返回进度，这里按「典型耗时」自行计时估算
 *  （到 96% 封顶，完成时由调用方隐藏，避免永远走不满）。 */
function GenProgress({ label, estimateSec, startAt }: { label: string; estimateSec: number; startAt: number }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 400)
    return () => window.clearInterval(t)
  }, [])
  const elapsed = Math.max(0, Math.floor((now - startAt) / 1000))
  const pct = Math.min(96, Math.round((elapsed / Math.max(1, estimateSec)) * 100))
  const remain = Math.max(0, estimateSec - elapsed)
  /* ⚠️ 超过预估时间后**不能一直显示同一句话**（用户报「卡在 96% 一点反应没有」）。
     进度封顶 96% 是故意的（等真实结果），但文案要**随时间变化**，否则看起来像死机。
     这里按「超了多久」分档给出不同的说法。 */
  const over = elapsed - estimateSec
  let tip: string
  if (over <= 0) {
    tip = `预计还需 ${remain}s`
  } else if (over < 15) {
    tip = `比预计稍慢（已超 ${over}s）`
  } else if (over < 45) {
    tip = `仍在处理（已等 ${elapsed}s）· 可继续操作`
  } else if (over < 120) {
    tip = `耗时偏长（已等 ${elapsed}s）· 若 3 分钟仍未完成会自动结束`
  } else {
    tip = `已等 ${Math.floor(elapsed / 60)} 分钟 · 正在重试或即将自动结束`
  }
  return (
    <div className="mt-2 rounded-md bg-[var(--c-info-bg)] px-2.5 py-2 text-[11px] text-[var(--c-accent-text)]">
      <div className="flex items-center justify-between">
        <span className="flex items-center gap-1.5">
          <Loader2 size={12} className="animate-spin" /> {label}
        </span>
        <span className="tabular-nums">{tip}</span>
      </div>
      <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-black/20">
        <div className="h-full rounded-full bg-[var(--c-accent)] transition-[width] duration-300"
             style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

// ===================== 脚本节点（分镜脚本表格） =====================
interface ScriptRow {
  id: string
  duration: string
  desc: string
  roles: string
  shot: string
  move: string
}

/** 脚本节点：把一段剧本拆成分镜表格（对齐 LibTV 的「脚本生成器」节点） */
export function ScriptNode({ id, data, selected }: NodeProps) {
  const d = data as unknown as WorkbenchNodeData
  const rf = useReactFlow()
  const nodes = useNodes()
  const edges = useEdges()
  /* 上游连线进来的节点 → 在卡片顶部显示缩略图（用户 2026-10-25：
     「连线后可以看见缩略图，其他节点也一样」）。文本节点没有图，
     就用方框图标占位，双击缩略图聚焦到那颗节点。 */
  const upstream = useMemo(() => {
    const ids = edges.filter((e) => e.target === id).map((e) => e.source)
    return ids.map((x) => nodes.find((n) => n.id === x)).filter(Boolean) as typeof nodes
  }, [edges, nodes, id])
  const typeIdx = nodes.filter((n) => n.type === 'script')
    .findIndex((n) => n.id === id) + 1
  const meta = (d.meta || {}) as Record<string, any>
  const [rows, setRows] = useState<ScriptRow[]>((meta.scriptRows as ScriptRow[]) || [])
  const [prompt, setPrompt] = useState<string>(meta.genScriptPrompt || '')
  const scriptTaRef = useRef<HTMLTextAreaElement | null>(null)
  useAutoGrow(prompt, scriptTaRef, 4)   // 提示词框跟着内容长高、向下延伸
  const [busy, setBusy] = useState<'' | 'ai'>('')
  const [aiStart, setAiStart] = useState(0)
  const [err, setErr] = useState('')

  // ---- 拆分用的对话模型（可点开、向上展开；空字符串 = 走 DeepSeek 官方通道）----
  const [chatModels, setChatModels] = useState<{ id: string; name: string; model: string }[]>([])
  const [splitModel, setSplitModel] = useState<string>(meta.splitModel || '')
  const [modelMenu, setModelMenu] = useState(false)
  /* 拆镜用的 Skill（对齐 BeefTV 的 skillRuntime：把该 Skill 规范注入提示词）。
     选择面板**直接复用 AI 对话栏那个 `SkillPickerPanel`**（同一份数据源
     `/api/deepseek/skill`、同一套样式与定位），不另造一份。
     ⚠️ 必须**显式**把 skill_paths 发给后端（哪怕空数组）——
        后端 `_inject_skill` 是**无条件**调用的：不传字段就注入「设置里全部启用的 Skill」
        并追加「只输出 200 字视频提示词、不要表格」的尾部指令，会把分镜 JSON 冲掉。 */
  const skillBtnRef = useRef<HTMLButtonElement | null>(null)
  const [skillMenu, setSkillMenu] = useState(false)
  const [splitSkill, setSplitSkill] = useState<string>(meta.splitSkill || '')
  const [splitSkillName, setSplitSkillName] = useState<string>(meta.splitSkillName || '')
  const [sbwOpen, setSbwOpen] = useState(false)   // 「自己编写分镜脚本」的三步向导
  const splitSkillLabel = splitSkill ? (splitSkillName || '已选 Skill') : '不使用 Skill'
  /* 参考图（对齐 LibTV 的「＋ 参考图」）：上传后挂在这颗节点上，
     拆分时随提示词一起发给模型（外接模型走多模态，官方通道会忽略）。 */
  const [scriptRefs, setScriptRefs] = useState<{ id: string; name: string }[]>(
    (meta.scriptRefs as { id: string; name: string }[]) || [])
  const refInputRef = useRef<HTMLInputElement>(null)
  const [scriptFull, setScriptFull] = useState(false)   // 放大编写浮层
  /* ⚠️⚠️ **取消选中就把弹层收掉**（用户 2026-10-25：
     「展开模型后点空白画布、再点节点，菜单还开着，要的是点空白直接关」）。
     根因：点空白只会让 `selected` 变 false、composer 从 DOM 卸掉，
     但 `modelMenu` 这个 **state 还在** → 重新选中时又原样弹出来。
     组件本身没被卸载，所以必须在失焦时显式复位。 */
  useEffect(() => {
    if (selected) return
    setModelMenu(false)
    setSkillMenu(false)
    setScriptFull(false)
  }, [selected])
  useEffect(() => {
    api.get('/api/custom-models')
      .then((r: any) => setChatModels((r.models || []).filter((m: any) => m.kind === 'chat')))
      .catch(() => setChatModels([]))
  }, [])

  // 持久化到节点 meta（与其它节点同样的 node:update 通道）
  useEffect(() => {
    const t = setTimeout(() => {
      window.dispatchEvent(new CustomEvent('node:update', {
        detail: { id, patch: { meta: { ...meta, scriptRows: rows, genScriptPrompt: prompt, splitModel, splitSkill, splitSkillName, scriptRefs } } },
      }))
    }, 400)
    return () => clearTimeout(t)
  }, [rows, prompt, splitModel, splitSkill, splitSkillName, scriptRefs, id, meta])

  /** 自己编写：按行拆成分镜 */
  const buildFromText = () => {
    const lines = prompt.split('\n').map((s) => s.trim()).filter(Boolean)
    if (!lines.length) { setErr('请先在下方输入脚本内容'); return }
    setRows((old) => [
      ...old,
      ...lines.map((l, i) => ({
        id: `sr${Date.now().toString(36)}${i}`,
        duration: '', desc: l, roles: '', shot: '', move: '',
      })),
    ])
    setPrompt(''); setErr('')
  }

  /** 剧本 / 角色 → 分镜：走 DeepSeek（需先在设置里登录） */
  /* 「剧本生成分镜脚本」这颗按钮**只负责准备上游剧本节点**，不调用模型
     （用户 2026-10-25：「连接参考文本节点到脚本节点的对话框，而不是点击就自动生成」）。
     真正的拆分由对话框右下角 ↑ 触发。 */
  const prepareScriptNode = () => {
    setErr('')
    spawnInputText(rf, id, '剧本')
    ;(window as unknown as { flashToast?: (m: string) => void })
      .flashToast?.('已建好「剧本」节点，改好后回到本节点点右下角 ↑ 生成')
  }

  /** 把向导产出的分镜写成纯文本（与 AI 那条同一套格式），落到「脚本生成器」文本节点 */
  const commitStoryboard = (list: SbwShot[]) => {
    const body = list.map((x, i) => [
      `【镜头 ${x.no || i + 1}】时长：${x.duration || '5s'}｜景别：${x.shot || '—'}｜运镜：${x.move || '—'}`,
      `画面：${x.desc || '—'}`,
      `台词：${x.dialogue || '无'}`,
    ].join('\n')).join('\n\n')
    try {
      const existed = rf.getEdges()
        .filter((e: any) => e.source === id)
        .map((e: any) => rf.getNode(e.target))
        .find((n: any) => n?.type === 'text' && n?.data?.title === '脚本生成器')
      if (existed) {
        window.dispatchEvent(new CustomEvent('node:update', {
          detail: { id: existed.id, patch: { content: body } },
        }))
      } else {
        spawnLinkedText(rf, id, body, { title: '脚本生成器', touched: true })
      }
    } catch { /* 建节点失败不影响 */ }
  }

  const aiSplit = async (withRoles: boolean) => {
    /* 剧本来源：**上游文本节点**（实时同步到 composer 的那份）> 节点正文。
       BeefTV 的短剧流水线也是这个方向（故事梗概/画风 → 分镜脚本）。 */
    /* 对话框里写的是「本次额外要求」；剧本原文在读上游节点（用户 2026-10-25：
       「剧本的内容不要导入脚本节点的对话输入框里面」）。 */
    const src = upstreamText || prompt.trim() || d.content || ''
    /* ⚠️ 没内容时**不要报错**（用户 2026-10-25：「点剧本生成分镜脚本被拦截了」）——
       空态那颗按钮点下去时，节点往往还没选中、下方输入框根本没出现，
       直接抛「请先在下方输入剧本内容」等于把人堵在门外。
       ✅ 正确做法：选中节点把输入框唤出来、聚焦，并给一句提示，让人接着打字。 */
    if (!src) {
      setErr('')
      /* 用户 2026-10-25：「点击后自动创建文本节点，而不是需要我输入」
         → 空态点按钮时**直接给一颗上游文本节点**（连到本脚本节点）让人写剧本，
            写完再点一次就会读它来拆。已存在就连过去选中，不重复建。 */
      /* 建一颗上游「剧本」文本节点，把示例剧本**写进节点正文**，并选中它。
         用户 2026-10-25 最终确认：示例要落在文本节点里，不是 composer。 */
      spawnInputText(rf, id, '剧本')
      ;(window as unknown as { flashToast?: (m: string) => void })
        .flashToast?.('已在左侧建好「剧本」节点，改好剧本后再点生成')
      return
    }
    setBusy('ai'); setErr(''); setAiStart(Date.now())
    try {
      const refImages = await Promise.all(scriptRefs.map(async (f) => {
        try {
          const blob = await (await fetch(fileRaw(f.id))).blob()
          const b64 = await new Promise<string>((res) => {
            const fr = new FileReader()
            fr.onload = () => res(String(fr.result).split(',')[1] || '')
            fr.readAsDataURL(blob)
          })
          return { name: f.name, mime: blob.type || 'image/png', b64 }
        } catch { return null }
      })).then((arr) => arr.filter(Boolean) as { name: string; mime: string; b64: string }[])
      const r = await api.post('/api/deepseek/chat', {
        /* ⚠️ `account_id` 是后端**必填**字段（少传直接 422）——
           脚本节点这一处之前漏了，所以「生成分镜」一直是坏的。
           文本节点走的是同一条通道、传空串由后端自己挑可用账号，这里照做。 */
        account_id: '',
        /* ⚠️⚠️ 拆镜规则**照搬 BeefTV 的「受保护执行契约」**
           （BeefTV: backend/internal/prompts/prompt_template_defaults.go
            → StoryboardExecutionContract / DefaultStoryboardPromptTemplate）。
           原文那套是 18 列 JSON Schema，我们表格只有 5 列，所以：
             · **拆镜的硬规则原样保留**（这几条才是「切得好不好」的关键）
             · 输出格式换成 5 字段的 JSON 数组（比「|」分隔的文本行好解析得多）
           规则来源逐条对应：
             1 单镜 ≤2 角色 / 1 主运镜 / 1 动作链  ← 「超限必须拆镜」
             2 台词 1 秒 ≈ 5 个中文字，单镜 ≤40 字 ← dialogue 字数上限
             3 一镜一运镜，要有起点/动机/停止点  ← 摄影机设计段
             4 大远景只建空间，对白用中近景/过肩  ← 「大远景只承担空间、规模」
             5 不可见信息转译成可见动作          ← 「意识到/回忆起→眼神、停顿、走位」
             6 只输出 JSON，不要 Markdown        ← promptOutputContract */
        prompt: `你是影视分镜导演。先理解故事目标、人物动机、冲突和情绪曲线，再把剧情转译成可执行、可拍摄的连续镜头；不要把剧情段落直接改写成镜头摘要。${withRoles ? '\n按角色与场景组织镜头，同场景连续发生的事件不要硬拆。' : ''}

【拆镜硬规则】
1. 单个镜头最多 2 名主要角色、1 个主运镜、1 条主要动作链；超过就必须拆成两个镜头。
2. 一镜一运镜：写清起点、动机、停止点；不要每个镜头都推拉摇移。
3. 台词按每秒约 5 个中文字估算，单镜台词不超过 40 字；超长必须拆镜或精简，不要拿台词承载长段叙述。
4. 景别要有节奏：大远景只用来建立空间与处境；对白与反应优先中景、近景、过肩或独立反应镜头。
5. 画面描述只写**看得见**的内容；把“意识到、回忆起、感到”改写成眼神、停顿、手部动作、走位或道具、环境的变化。
6. 保持角色外貌、服装、道具和空间关系前后一致。

【输出格式（固定，不要改）】
只输出分镜脚本纯文本，**不要 JSON、不要 Markdown 表格、不要代码块、不要解释**。
每一个镜头写成一个段落，严格按这个模板（字段名和顺序都不要变）：

【镜头 1】时长：6s｜景别：大远景｜运镜：固定，大远景起→停在仓库门口
画面：这一镜里看得见的画面与动作
台词：（没有就写「台词：无」）

【镜头 2】时长：5s｜景别：全景｜运镜：横移跟拍，全景起→停在卷帘门外
画面：……
台词：……

……以此类推，镜头号从 1 连续编号，中间空一行。

【剧本】
${src}`,
        canvas_id: (window.location.hash.match(/#\/c\/([a-z0-9]+)/) || [])[1],
        model_type: 'default',
        // 选了外接对话模型就传 custom:<id>，后端会分流到该模型的 OpenAI 兼容接口；
        // 留空则保持原来的 DeepSeek 官方通道。
        ...(splitModel ? { model: splitModel } : {}),
        /* Skill 注入：选了就只注入那一个；没选就传**空数组**（= 明确不注入），
           不能省字段 —— 省了后端会注入全部启用的 Skill + 视频提示词尾部指令。
           `skill_mode: 'chat'` 让尾部指令变成「按该 Skill 规范直接出结果」，
           不套「200 字视频提示词」那条（那条会把 JSON 分镜砍掉）。 */
        use_skill: true,
        skill_paths: splitSkill ? [splitSkill] : [],
        skill_mode: 'chat',
        // 参考图：转成 dataURL 一起送（外接多模态模型能吃；官方通道会忽略）
        ...(refImages.length ? { images: refImages } : {}),
      })
      /* ⚠️⚠️ 拆分结果**只落到一颗新建文本节点**里（用户 2026-10-25 确认：
         「生成的分镜脚本输入到新建的一个自己编写内容的文本节点」，表格不再填）。
         输出是**分镜脚本纯文本**（提示词里已把格式钉死），所以这里不做解析，
         直接取模型输出原文写进节点。
         · 标题「脚本生成器」、`touched: true` → 按「自己编写内容」的成品态渲染
         · 连线：脚本节点 → 文本节点
         · 重复点「生成」不重复建节点，已经连出去过一颗就原地更新 */
      const storyboard = String(r.text || '').trim()
      if (!storyboard) throw new Error('模型没有返回分镜脚本内容')
      try {
        const existed = rf.getEdges()
          .filter((e: any) => e.source === id)
          .map((e: any) => rf.getNode(e.target))
          .find((n: any) => n?.type === 'text' && n?.data?.title === '脚本生成器')
        if (existed) {
          window.dispatchEvent(new CustomEvent('node:update', {
            detail: { id: existed.id, patch: { content: storyboard } },
          }))
        } else {
          spawnLinkedText(rf, id, storyboard, { title: '脚本生成器', touched: true })
        }
      } catch { /* 建节点失败不影响生成结果 */ }
      setPrompt('')
    } catch (e) {
      setErr(`${(e as Error).message || e}（若提示未登录，请先在设置里登录 DeepSeek）`)
    } finally {
      setBusy('')
    }
  }

  /* 上游**第一颗**有内容的文本节点（用户 2026-10-25 确认：多颗时只取第一颗）。
     它的正文会**实时同步**到下方对话框；在对话框里改动**不回写**节点。 */
  const upstreamText = useMemo(() => {
    try {
      const srcIds = rf.getEdges().filter((e: any) => e.target === id).map((e: any) => e.source)
      for (const sid of srcIds) {
        const n: any = rf.getNode(sid)
        if (n?.type === 'text') {
          const c = String(n?.data?.content || '')
          if (c.trim()) return c
        }
      }
    } catch { /* 忽略 */ }
    return ''
  }, [rf, id, nodes])

  /** 胶囊上显示的名字：空 = DeepSeek 官方通道 */
  const splitModelLabel = splitModel
    ? (chatModels.find((m) => `custom:${m.id}` === splitModel)?.name || '外接模型')
    : 'DeepSeek'

  return (
    <div className="canvas-node relative" style={{ width: d.width || 320, minHeight: d.height || 320 }}
         /* ⚠️⚠️ **双击节点空白处 → 聚焦并居中**（用户 2026-10-25：
            「文本/音频/脚本节点双击无法居中聚焦」；图片 / 视频节点本来就有）。
            ⚠️ 双击**表格 / 按钮 / 输入框 / 标题栏**时不触发 —— 它们各有自己的行为。 */
         onDoubleClick={(e) => {
           const t = e.target as HTMLElement
           // 表格/按钮自带双击语义（选单元格等）→ 仍然排除；
           // 但「尝试:」那种空态按钮不算，交给统一判据放行。
           if (t.closest('table')) return
           if (!canFocusOnDblClick(t)) return
           e.stopPropagation()
           window.dispatchEvent(new CustomEvent('canvas:focus-node', { detail: { id } }))
         }}>
      {/* 默认端口（无 id）：老连线挂它上面，不能删 */}
      <PortHandle nodeId={id} type="target" />
      <div className="node-title">
        <FileText size={12} className="shrink-0" />
        {/* 自定义名存在时直接显示它；没有才回落「脚本节点 N」 */}
        <EditableNodeTitle id={id} title={d.title}
                           fallback={<>脚本节点 {typeIdx}</>} />
        {rows.length > 0 && (
          <span className="node-title-dim ml-auto whitespace-nowrap">{rows.length} 个分镜</span>
        )}
      </div>


      <div className="node-body">
        {rows.length === 0 ? (
          /* 已连上游文本节点 → 只显示居中图标（用户 2026-10-25 图2）；
             剧本已经有了，不再摆「尝试:」三个入口。 */
          <div className="node-empty items-stretch">
            <div className="mx-auto"><AlignLeft size={56} strokeWidth={2.5} /></div>
            {true && (
            <div className="w-full">
              <div className="try-title">尝试:</div>
              {/* ⚠️ 这两颗**只准备上游「剧本」节点**，不调模型（见 prepareScriptNode） */}
              <button className="try-item"
                      onClick={(e) => { e.stopPropagation(); prepareScriptNode() }}>
                <Sparkle size={14} className="shrink-0" />
                剧本生成分镜脚本
              </button>
              <button className="try-item"
                      onClick={(e) => { e.stopPropagation(); prepareScriptNode() }}>
                <Wand2 size={14} className="shrink-0" />
                角色生成分镜脚本
              </button>
              <button className="try-item" onClick={(e) => { e.stopPropagation(); setSbwOpen(true) }}>
                <Plus size={14} className="shrink-0" /> 自己编写分镜脚本
              </button>
            </div>
            )}
          </div>
        ) : (
          /* 分镜表格：序号 / 时长 / 画面描述（其余字段在全屏编辑里补） */
          <table className="w-full table-fixed border-collapse text-[11px]">
            <thead>
              <tr className="text-[var(--c-fg-5)]">
                <th className="w-7 border-b border-[var(--c-border)] py-1 text-left font-normal">#</th>
                <th className="w-10 border-b border-[var(--c-border)] py-1 text-left font-normal">时长</th>
                <th className="border-b border-[var(--c-border)] py-1 pl-1 text-left font-normal">画面描述</th>
                <th className="w-6" />
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.id} className="align-top">
                  <td className="py-1 text-[var(--c-fg-5)]">{i + 1}</td>
                  <td className="py-1">
                    <input
                      value={r.duration}
                      onChange={(e) => setRows((old) => old.map((x) => x.id === r.id ? { ...x, duration: e.target.value } : x))}
                      placeholder="3s"
                      className="nodrag w-full !border-none !bg-transparent !p-0 text-[11px] outline-none"
                    />
                  </td>
                  <td className="py-1 pl-1">
                    <textarea
                      value={r.desc}
                      rows={Math.min(4, Math.max(1, Math.ceil(r.desc.length / 18)))}
                      onChange={(e) => setRows((old) => old.map((x) => x.id === r.id ? { ...x, desc: e.target.value } : x))}
                      placeholder="描述这个镜头…"
                      className="nodrag nowheel w-full resize-none !border-none !bg-transparent !p-0 text-[11px] leading-snug outline-none"
                    />
                  </td>
                  <td className="py-1 text-right">
                    <button className="node-toolbar-btn danger !h-5 !w-5" title="删除该分镜"
                            onClick={() => setRows((old) => old.filter((x) => x.id !== r.id))}>
                      <Trash2 size={11} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {err && <div className="mt-1.5 rounded-md bg-[var(--c-danger-bg)] px-2 py-1 text-[11px] text-[var(--c-danger)]">{err}</div>}
        {busy === 'ai' && <GenProgress label="DeepSeek 正在拆分镜表" estimateSec={35} startAt={aiStart} />}
      </div>

      {/* composer：输入脚本（对齐 LibTV 的脚本输入卡）
         顶部「＋ 参考图」+ 右上放大；中间提示词；底部模型胶囊（点开向上弹）+ 发送。
         ⚠️ 弹层打开时必须给 composer 挂 `composer-noclip`（它平时 overflow:hidden，
            模型面板是 absolute 向上弹的，不放开会被裁掉 —— 用户报的「展开模型有 bug」就是这个）。 */}
      {selected && (
        <div className={`node-composer nodrag nowheel sc-composer${modelMenu ? ' composer-noclip' : ''}`}
             onDoubleClick={(e) => e.stopPropagation()}>
          <div className="sc-head">
            <button className="sc-ref" onClick={(e) => { e.stopPropagation(); refInputRef.current?.click() }}
                    title="添加参考图（拆分时一起交给模型）">
              <Plus size={13} /> 参考图
            </button>
            <button className="sc-ico ml-auto" title="放大编写"
                    onClick={(e) => { e.stopPropagation(); setScriptFull(true) }}>
              <Maximize2 size={14} />
            </button>
          </div>

          {scriptRefs.length > 0 && (
            <div className="sc-refs">
              {scriptRefs.map((f, i) => (
                <span key={f.id} className="sc-ref-thumb" title={f.name}>
                  <img src={fileRaw(f.id)} alt="" draggable={false} />
                  <i className="sc-ref-idx">{i + 1}</i>
                  <button className="sc-ref-x" title="移除"
                          onClick={(e) => {
                            e.stopPropagation()
                            setScriptRefs((old) => old.filter((x) => x.id !== f.id))
                          }}><X size={9} /></button>
                </span>
              ))}
            </div>
          )}

          {/* 上游参考（用户 2026-10-25：缩略图应该在**对话框里**，不该占着节点卡片） */}
          {upstream.length > 0 && (
        <div className="tn-ref-row sc-upstream" data-ref-rows>
              {upstream.map((n, i) => {
            const dd = n.data as Record<string, unknown>
            const fid = dd.fileId as string | undefined
            const isVideo = n.type === 'video'
            const isText = n.type === 'text'
            return (
              <button key={n.id} type="button"
                      className={`tn-ref-thumb${fid ? '' : ' is-empty'}`}
                      title={`上游${isVideo ? '视频' : isText ? '文本' : '图片'}｜双击聚焦该节点`}
                      onDoubleClick={(e) => {
                        e.stopPropagation()
                        window.dispatchEvent(new CustomEvent('canvas:focus-node', { detail: { id: n.id } }))
                      }}>
                {fid
                  ? <img src={fileRaw(fid)} alt="" draggable={false} />
                  : <span className="tn-ref-ph">
                      {isVideo ? <Video size={26} strokeWidth={2} />
                        : isText ? <FileText size={24} strokeWidth={2} />
                          : <ImageIcon size={24} strokeWidth={2} />}
                    </span>}
                <span className="tn-ref-badge">{i + 1}</span>
              </button>
            )
          })}
        </div>
      )}

          <textarea
            ref={scriptTaRef}
            className="nodrag nowheel sc-ta"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="描述剧情片段、故事，为你生成分镜脚本"
            rows={4}
          />

          <input ref={refInputRef} type="file" accept="image/*" hidden
                 onChange={async (e) => {
                   const f = e.target.files?.[0]
                   e.target.value = ''
                   if (!f) return
                   try {
                     const up = await api.upload(f, 'image')
                     setScriptRefs((old) => [...old, { id: up.id, name: up.name }])
                   } catch { setErr('参考图上传失败') }
                 }} />

          <div className="sc-foot">
            {/* 模型：点开向上弹（LibTV 就长这样：图标 + 名字 + 小箭头） */}
            <div className="relative">
              <button className="sc-model" title="选择拆分用的对话模型"
                      onClick={(e) => { e.stopPropagation(); setModelMenu((v) => !v) }}>
                {splitModel ? <Bot size={14} /> : <Sparkles size={14} />}
                <span className="max-w-[132px] truncate">{splitModelLabel}</span>
                <ChevronDown size={12} className={`opacity-55 ${modelMenu ? 'rotate-180' : ''}`} />
              </button>
              {modelMenu && (
                <div className="model-panel nodrag nowheel" onDoubleClick={(e) => e.stopPropagation()}>
                  <button className={`model-item ${splitModel === '' ? 'active' : ''}`}
                          onClick={(e) => { e.stopPropagation(); setSplitModel(''); setModelMenu(false) }}>
                    <ModelIcon name="DeepSeek" />
                    <span className="model-txt"><b>DeepSeek</b>
                      {splitModel === '' && <i>官方通道</i>}</span>
                  </button>
                  {chatModels.map((m) => {
                    const v = `custom:${m.id}`
                    return (
                      <button key={m.id} className={`model-item ${splitModel === v ? 'active' : ''}`}
                              onClick={(e) => { e.stopPropagation(); setSplitModel(v); setModelMenu(false) }}>
                        <ModelIcon name={m.name || m.model} />
                        <span className="model-txt"><b>{m.name || m.model}</b>
                          {splitModel === v && <i>{m.model}</i>}</span>
                      </button>
                    )
                  })}
                </div>
              )}
            </div>

            {/* Skill：选了就把该 Skill 规范注入提示词（对齐 BeefTV 的 skillRuntime） */}
            <div className="relative">
              <button ref={skillBtnRef} className="sc-model sc-skill" title="拆镜时套用的 Skill 规范"
                      onClick={(e) => { e.stopPropagation(); setSkillMenu((v) => !v); setModelMenu(false) }}>
                <Sparkles size={14} className={splitSkill ? '' : 'opacity-55'} />
                <span className="max-w-[112px] truncate">{splitSkillLabel}</span>
                <ChevronDown size={12} className={`opacity-55 ${skillMenu ? 'rotate-180' : ''}`} />
              </button>
              {skillMenu && (
                <SkillPickerPanel
                  selected={splitSkill}
                  anchorRef={skillBtnRef}
                  onPick={(pk) => {
                    if (pk.type === 'skill') {
                      setSplitSkill(pk.path)
                      setSplitSkillName(pk.name)
                    }
                    setSkillMenu(false)
                  }}
                  onClose={() => setSkillMenu(false)} />
              )}
            </div>

            <div className="ml-auto flex items-center gap-1.5">
              <button className="sc-ico" title="按行拆成分镜（不调用模型）"
                      onClick={(e) => { e.stopPropagation(); buildFromText() }}>
                <AlignLeft size={14} />
              </button>
              <button className="sc-send" title="让模型拆成分镜"
                      disabled={busy === 'ai'}
                      onClick={(e) => { e.stopPropagation(); aiSplit(false) }}>
                {busy === 'ai' ? <Loader2 size={15} className="animate-spin" /> : '↑'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 放大编写：复用文本节点的 fs 面板样式（遮罩 + 居中大面板） */}
      {scriptFull && createPortal(
        <div className="fs-mask" onMouseDown={(e) => { if (e.target === e.currentTarget) setScriptFull(false) }}>
          <div className="fs-panel">
            <div className="fs-corner">
              <button className="fs-collapse" title="收起" onClick={() => setScriptFull(false)}>⤡</button>
            </div>
            <textarea autoFocus value={prompt}
                      onChange={(e) => setPrompt(e.target.value)}
                      onKeyDown={(e) => { if (e.key === 'Escape') setScriptFull(false) }}
                      className="nodrag nowheel fs-textarea"
                      placeholder="描述剧情片段、故事，为你生成分镜脚本" />
            <div className="fs-foot">
              <span className="engine-pill">
                {splitModel ? <Bot size={13} /> : <Sparkles size={13} />}
                <span>{splitModelLabel}</span>
              </span>
              <div className="ml-auto flex items-center gap-2">
                <button className="composer-send" title="生成分镜"
                        onClick={() => { setScriptFull(false); void aiSplit(false) }}>↑</button>
              </div>
            </div>
          </div>
        </div>,
        document.body,
      )}

      {/* 三步向导（全屏）：自己编写分镜脚本 */}
      <StoryboardWizard
        open={sbwOpen}
        onClose={() => setSbwOpen(false)}
        initial={rows.map((r) => ({
          id: r.id, no: String(rows.indexOf(r) + 1),
          duration: r.duration || '5s', desc: r.desc || '',
          shot: r.shot || '', light: '', dialogue: r.roles || '',
          sfx: '', move: r.move || '', final: '',
        }))}
        onDone={(list) => commitStoryboard(list)}
      />

      <PortHandle nodeId={id} type="source" />
    </div>
  )
}
