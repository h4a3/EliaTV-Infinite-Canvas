// 画布对齐与自动整理。
//
// 移植自 BeefTV `web/src/lib/canvas/canvas-layout.ts`（MIT），
// 按我方 React Flow 的节点模型改写：对方节点尺寸在 node.width/height 上，
// 我方在 node.data.width/height（未设置时回退默认尺寸）。
//
// 两类能力：
//  1) alignCanvasNodes —— 8 种对齐/等距（左中右上中下、水平等距、垂直等距）
//  2) layoutCanvasAuto —— 自动整理：有连线走「拓扑层级 + 媒体泳道」，无连线走「按类型网格」

import type { Edge, Node } from '@xyflow/react'

export type AlignMode =
  | 'left' | 'centerX' | 'right'
  | 'top' | 'centerY' | 'bottom'
  | 'distributeX' | 'distributeY'

export type LayoutLane = 'text' | 'image' | 'video' | 'audio'

/* ── 一键整理的分组（用户 2026-10-17 定的规则）────────────────────────
   · 图片节点要区分**人物 / 场景 / 道具**，每一类单独一行；
   · 同一类**每 6 个换一行**，不要一直向下延伸；
   · 视频节点离其他节点**更远**一点。
   ──────────────────────────────────────────────────────────────────── */
export type LayoutGroup = 'text' | 'person' | 'scene' | 'prop' | 'image' | 'video' | 'audio'

/** 组的先后顺序：从上到下按这个排 */
const GROUP_ORDER: LayoutGroup[] = ['text', 'person', 'scene', 'prop', 'image', 'video', 'audio']

export const GROUP_LABEL: Record<LayoutGroup, string> = {
  text: '文本节点',
  person: '人物图片',
  scene: '场景图片',
  prop: '道具图片',
  image: '其他图片',
  video: '视频节点',
  audio: '音频节点',
}

/* 用户 2026-10-17 最终口径：**竖着一列**排。
   · 一列竖着放 6 个，第 7 个换到**右边一列**；
   · 图片按分类分列：人物图片一列、场景图片一列、道具图片一列……
   · 组与组横向排开，视频组左右额外留白（离远点）。 */
const PER_COL = 6                 // 每列最多 6 个
const GROUP_GAP = 110             // 组与组之间的横向间距
const VIDEO_EXTRA_GAP = 420       // 视频组左右额外留白（用户：「离远一些」）

/** 图片节点属于哪一类：先看用户标注的 `data.imgRole`，没有就按标题/提示词关键词推断。 */
export function imageGroupOf(n: Node): 'person' | 'scene' | 'prop' | 'image' {
  const d = (n.data || {}) as Record<string, unknown>
  const role = String(d.imgRole || '')
  if (role === 'person' || role === 'scene' || role === 'prop') return role
  // 兜底：标题 + 提示词（AI 生成时会把描述写在 genPrompt 里）
  const meta = (d.meta || {}) as Record<string, unknown>
  const text = [d.title, d.genPrompt, meta.genPrompt, meta.role]
    .map((v) => String(v || '')).join(' ')
  if (/(人物|角色|人像|主角|模特|肖像|脸|服装|人物图)/.test(text)) return 'person'
  if (/(场景|背景|环境|风景|室内|室外|街道|房间|场景图)/.test(text)) return 'scene'
  if (/(道具|物品|物件|器物|道具图)/.test(text)) return 'prop'
  return 'image'
}

/** 节点属于哪一组 */
export function groupOf(n: Node): LayoutGroup {
  if (n.type === 'video') return 'video'
  if (n.type === 'audio') return 'audio'
  if (n.type === 'image') return imageGroupOf(n)
  return 'text'
}

const FLOW_COLUMN_GAP = 120   // 拓扑层级之间的横向间距
const LANE_GAP = 96           // 泳道之间的纵向间距
const LANE_NODE_GAP = 36      // 同一泳道内堆叠的纵向间距
const GRID_NODE_GAP = 32      // 网格单元格间距
const LANE_ORDER: LayoutLane[] = ['text', 'image', 'video', 'audio']

/**
 * 画布网格间距（flow 坐标）。
 * 这个值同时是：① 画布点阵 `<Background gap>`；② 拖动时的吸附步长 `snapGrid`。
 * 两边必须同源 —— 一旦不同源，拖完的节点就会落在两个点中间，看起来「吸歪了」。
 */
/* 网格吸附格：BeefTV 用的是 **16px**（use-canvas-selection-controller.ts
   的 snapCanvasOffsetToGrid(..., 16)）。用户 2026-10-21 要求网格吸附也套用 BeefTV
   → 吸附格、背景网格、自动整理取整全部统一成 16。 */
export const GRID_SIZE = 16

const DEFAULT_W = 320
const DEFAULT_H = 320

/** 读节点尺寸：data.width/height 优先，都没有时用 320×320 */
export function nodeSize(n: Node): { w: number; h: number } {
  const d = (n.data || {}) as { width?: number | null; height?: number | null }
  return {
    w: typeof d.width === 'number' && d.width > 0 ? d.width : DEFAULT_W,
    h: typeof d.height === 'number' && d.height > 0 ? d.height : DEFAULT_H,
  }
}

/** 节点属于哪条泳道（按类型），未知类型归到 text */
export function laneOf(n: Node): LayoutLane {
  if (n.type === 'video') return 'video'
  if (n.type === 'audio') return 'audio'
  if (n.type === 'image') return 'image'
  return 'text'
}

/**
 * 对齐一组节点。返回 id → 新坐标；传入不足 2 个时返回空 Map（不做无意义的"对齐"）。
 *
 * distributeX/Y 的语义与 BeefTV 一致：**在原有包围盒内**重新均分间距，
 * 节点自身大小不变，只改位置。
 */
export function alignCanvasNodes(nodes: Node[], mode: AlignMode): Map<string, { x: number; y: number }> {
  const out = new Map<string, { x: number; y: number }>()
  if (nodes.length < 2) return out

  const sizes = new Map(nodes.map((n) => [n.id, nodeSize(n)]))
  const left = Math.min(...nodes.map((n) => n.position.x))
  const top = Math.min(...nodes.map((n) => n.position.y))
  const right = Math.max(...nodes.map((n) => n.position.x + (sizes.get(n.id)?.w ?? 0)))
  const bottom = Math.max(...nodes.map((n) => n.position.y + (sizes.get(n.id)?.h ?? 0)))
  const centerX = (left + right) / 2
  const centerY = (top + bottom) / 2

  if (mode === 'distributeX') {
    const sorted = [...nodes].sort((a, b) => a.position.x - b.position.x)
    const totalW = sorted.reduce((s, n) => s + (sizes.get(n.id)?.w ?? 0), 0)
    const gap = (right - left - totalW) / Math.max(1, sorted.length - 1)
    let x = left
    for (const n of sorted) {
      out.set(n.id, { x, y: n.position.y })
      x += (sizes.get(n.id)?.w ?? 0) + gap
    }
    return out
  }

  if (mode === 'distributeY') {
    const sorted = [...nodes].sort((a, b) => a.position.y - b.position.y)
    const totalH = sorted.reduce((s, n) => s + (sizes.get(n.id)?.h ?? 0), 0)
    const gap = (bottom - top - totalH) / Math.max(1, sorted.length - 1)
    let y = top
    for (const n of sorted) {
      out.set(n.id, { x: n.position.x, y })
      y += (sizes.get(n.id)?.h ?? 0) + gap
    }
    return out
  }

  for (const n of nodes) {
    const sz = sizes.get(n.id) ?? { w: DEFAULT_W, h: DEFAULT_H }
    const x = mode === 'left' ? left
      : mode === 'centerX' ? centerX - sz.w / 2
      : mode === 'right' ? right - sz.w
      : n.position.x
    const y = mode === 'top' ? top
      : mode === 'centerY' ? centerY - sz.h / 2
      : mode === 'bottom' ? bottom - sz.h
      : n.position.y
    out.set(n.id, { x, y })
  }
  return out
}

/**
 * 自动整理：按 BeefTV 的规则 ——
 *   · 有连线 → Kahn 拓扑分层定横向层级（依赖方向左→右），同层内按媒体类型分泳道纵向排布
 *   · 无连线 → 按媒体类型分行，各行内部用网格（列数 = ceil(sqrt(n))，上限 4）
 *   · 环形连接的节点统一留在第 0 层，避免分层死循环
 */
export function layoutCanvasAuto(nodes: Node[], edges: Edge[]): Map<string, { x: number; y: number }> {
  if (nodes.length < 2) return new Map()
  const ids = new Set(nodes.map((n) => n.id))
  const relevant = edges.filter((e) => ids.has(e.source) && ids.has(e.target))

  const left = Math.min(...nodes.map((n) => n.position.x))
  const top = Math.min(...nodes.map((n) => n.position.y))

  /* ⚠️ 用户 2026-10-17 明确要的是「按类型分组 + 每 6 个换行」，**不再**按连线拓扑分层
     （拓扑分层是纵向堆叠，节点一多就一直往下延伸，正是他抱怨的）。
     连线仍然保留（只是不再决定坐标），需要拓扑版可以再切回去。 */
  return layoutByGroups(nodes, left, top)
}

/**
 * 按分组排布：**一列竖排 PER_COL(6) 个，第 7 个换到右边一列**；组与组横向排开。
 * 图片按分类分列 —— 人物一列、场景一列、道具一列。
 * 视频组左右额外留 VIDEO_EXTRA_GAP（用户：视频节点要离其他节点更远）。
 */
function layoutByGroups(
  nodes: Node[], left: number, top: number,
): Map<string, { x: number; y: number }> {
  const out = new Map<string, { x: number; y: number }>()
  const sizes = new Map(nodes.map((n) => [n.id, nodeSize(n)]))

  // 单元格按该组内最大尺寸算，整组对齐（不同尺寸也不会参差不齐）
  let x = left
  for (const g of GROUP_ORDER) {
    const laneNodes = nodes
      .filter((n) => groupOf(n) === g)
      .sort((a, b) => a.position.y - b.position.y || a.position.x - b.position.x)
    if (!laneNodes.length) continue

    const cellW = Math.max(...laneNodes.map((n) => sizes.get(n.id)?.w ?? 0)) + GRID_NODE_GAP
    const cellH = Math.max(...laneNodes.map((n) => sizes.get(n.id)?.h ?? 0)) + GRID_NODE_GAP
    const cols = Math.ceil(laneNodes.length / PER_COL)

    laneNodes.forEach((n, i) => {
      out.set(n.id, {
        x: x + Math.floor(i / PER_COL) * cellW,   // 第 7 个换到右边一列
        y: top + (i % PER_COL) * cellH,           // 列内竖着排
      })
    })
    x += cols * cellW + (g === 'video' ? VIDEO_EXTRA_GAP : GROUP_GAP)
  }
  return out
}

/** 拓扑分层 + 媒体泳道 */
function layoutByFlow(
  nodes: Node[], edges: Edge[], left: number, top: number,
): Map<string, { x: number; y: number }> {
  const out = new Map<string, { x: number; y: number }>()
  const inbound = new Map<string, number>(nodes.map((n) => [n.id, 0]))
  const outbound = new Map<string, string[]>(nodes.map((n) => [n.id, []]))

  for (const e of edges) {
    inbound.set(e.target, (inbound.get(e.target) ?? 0) + 1)
    outbound.get(e.source)?.push(e.target)
  }

  // Kahn 拓扑分层：入度为 0 的进队，逐层推进
  const queue = nodes.filter((n) => !inbound.get(n.id)).map((n) => n.id)
  const layer = new Map<string, number>(queue.map((id) => [id, 0]))
  while (queue.length) {
    const id = queue.shift()!
    const lv = layer.get(id) ?? 0
    for (const target of outbound.get(id) ?? []) {
      layer.set(target, Math.max(layer.get(target) ?? 0, lv + 1))
      inbound.set(target, (inbound.get(target) ?? 1) - 1)
      if (!inbound.get(target)) queue.push(target)
    }
  }
  // 环形连接（分层没算到的）统一落到第 0 层
  for (const n of nodes) if (!layer.has(n.id)) layer.set(n.id, 0)

  const sizes = new Map(nodes.map((n) => [n.id, nodeSize(n)]))
  // 每一层的 x
  const layers = [...new Set(layer.values())].sort((a, b) => a - b)
  const layerX = new Map<number, number>()
  let x = left
  for (const lv of layers) {
    layerX.set(lv, x)
    const maxW = Math.max(...nodes.filter((n) => layer.get(n.id) === lv)
      .map((n) => sizes.get(n.id)?.w ?? 0))
    x += maxW + FLOW_COLUMN_GAP
  }

  // 每条泳道内部按层堆叠
  let laneTop = top
  for (const lane of LANE_ORDER) {
    const laneNodes = nodes.filter((n) => laneOf(n) === lane)
    if (!laneNodes.length) continue
    const stacks = new Map<number, Node[]>()
    for (const n of laneNodes) {
      const lv = layer.get(n.id) ?? 0
      stacks.set(lv, [...(stacks.get(lv) ?? []), n])
    }
    let laneHeight = 0
    for (const stack of stacks.values()) {
      const h = stack.reduce((s, n) => s + (sizes.get(n.id)?.h ?? 0), 0)
        + Math.max(0, stack.length - 1) * LANE_NODE_GAP
      laneHeight = Math.max(laneHeight, h)
    }
    for (const [lv, stack] of stacks) {
      let y = laneTop
      const sorted = [...stack].sort((a, b) => a.position.y - b.position.y || a.position.x - b.position.x)
      for (const n of sorted) {
        out.set(n.id, { x: layerX.get(lv) ?? left, y })
        y += (sizes.get(n.id)?.h ?? 0) + LANE_NODE_GAP
      }
    }
    laneTop += laneHeight + LANE_GAP
  }
  return out
}

/** 无连线：按媒体类型分行，行内网格 */
function layoutByLaneGrid(
  nodes: Node[], left: number, top: number,
): Map<string, { x: number; y: number }> {
  const out = new Map<string, { x: number; y: number }>()
  const sizes = new Map(nodes.map((n) => [n.id, nodeSize(n)]))
  let laneTop = top

  for (const lane of LANE_ORDER) {
    const laneNodes = nodes
      .filter((n) => laneOf(n) === lane)
      .sort((a, b) => a.position.y - b.position.y || a.position.x - b.position.x)
    if (!laneNodes.length) continue

    const columns = Math.min(4, Math.max(1, Math.ceil(Math.sqrt(laneNodes.length))))
    const cellW = Math.max(...laneNodes.map((n) => sizes.get(n.id)?.w ?? 0)) + GRID_NODE_GAP
    const cellH = Math.max(...laneNodes.map((n) => sizes.get(n.id)?.h ?? 0)) + GRID_NODE_GAP
    laneNodes.forEach((n, i) => {
      out.set(n.id, {
        x: left + (i % columns) * cellW,
        y: laneTop + Math.floor(i / columns) * cellH,
      })
    })
    laneTop += Math.ceil(laneNodes.length / columns) * cellH - GRID_NODE_GAP + LANE_GAP
  }
  return out
}