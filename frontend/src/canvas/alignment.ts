/* ── 拖动对齐（参考线 + 吸附）─────────────────────────────────────────────
 *  **原样移植自 BeefTV**（tools/_ref/BeefTV）：
 *    · `web/src/lib/canvas/canvas-project-domain.ts`
 *        - createNodeAlignmentContext()
 *        - calculateNodeAlignment()
 *    · `web/src/pages/canvas/use-canvas-selection-controller.ts`
 *        - snapCanvasOffsetToGrid()
 *
 *  为什么整体换用 BeefTV 的实现（用户 2026-10-21）：
 *  我们自己那版是**拿 DOM 矩形（屏幕坐标）**算的，而节点的标题 `.node-title` 是
 *  绝对定位在卡片上方的 → 同一批节点里"有时对标题、有时对卡片"，很难对齐。
 *  BeefTV 的实现全部基于**数据坐标**（node.position + node.width/height，flow 坐标），
 *  标题压根不参与 → 口径天然统一。
 *
 *  与 BeefTV 一致的三个要点：
 *  ① 锚点**按位配对**：左↔左、中↔中、右↔右（我们那版是全交叉，会吸到不该吸的边）。
 *  ② 阈值随缩放换算：`7 / zoom`（屏幕恒为 7px）。
 *  ③ 网格吸附吸的是**偏移量**而不是绝对坐标：
 *     `round((anchor + offset) / grid) * grid - anchor`
 *     → 多选一起拖动时相对位置不会被网格打散。
 */

export interface AlignNodeLike {
  id: string
  position: { x: number; y: number }
  /** 节点宽高（BeefTV 直接放在 node 上；我们存在 data.width / data.height） */
  width?: number
  height?: number
  parentId?: string | null
  /** 批量子节点：挂在 batchRoot 上，未展开时不参与对齐 */
  batchRootId?: string | null
  /** 折叠的 frame 容器内的节点不参与对齐 */
  collapsed?: boolean
}

export interface NodeAlignmentContext {
  movingBounds: { left: number; top: number; right: number; bottom: number }
  targets: { x: number[]; y: number[] }[]
}

export interface Position2 { x: number; y: number }
/** 初始位置要带 id（用来认哪些是"被拖动的"） */
export interface InitialPosition extends Position2 { id: string }

/** 建立对齐上下文：被拖动的那组 + 其它可作为对齐目标的节点 */
export function createNodeAlignmentContext(
  nodes: AlignNodeLike[],
  initialPositions: InitialPosition[],
): NodeAlignmentContext | null {
  const movingIds = new Set(initialPositions.map((item) => item.id))
  const initialById = new Map(initialPositions.map((item) => [item.id, item] as const))
  const movingNodes = nodes.filter((node) => movingIds.has(node.id))
  if (!movingNodes.length) return null

  const nodeById = new Map(nodes.map((node) => [node.id, node] as const))
  const left = Math.min(...movingNodes.map((node) => initialById.get(node.id)?.x ?? node.position.x))
  const top = Math.min(...movingNodes.map((node) => initialById.get(node.id)?.y ?? node.position.y))
  const right = Math.max(
    ...movingNodes.map((node) => (initialById.get(node.id)?.x ?? node.position.x) + (node.width || 0)))
  const bottom = Math.max(
    ...movingNodes.map((node) => (initialById.get(node.id)?.y ?? node.position.y) + (node.height || 0)))

  const targets = nodes.flatMap((node) => {
    if (movingIds.has(node.id)) return []
    // 折叠的 frame 容器内的节点不参与（BeefTV 同款规则）
    const parent = node.parentId ? nodeById.get(node.parentId) : null
    if (parent && parent.collapsed) return []
    return [{
      x: [node.position.x, node.position.x + (node.width || 0) / 2, node.position.x + (node.width || 0)],
      y: [node.position.y, node.position.y + (node.height || 0) / 2, node.position.y + (node.height || 0)],
    }]
  })

  return { movingBounds: { left, top, right, bottom }, targets }
}

/** 按锚点配对算出最佳对齐位移，并给出参考线的位置（flow 坐标） */
export function calculateNodeAlignment(
  context: NodeAlignmentContext | null,
  rawOffset: Position2,
  threshold: number,
): { offset: Position2; guides: { vertical?: number; horizontal?: number } } {
  if (!context) return { offset: rawOffset, guides: {} }
  const { left, top, right, bottom } = context.movingBounds
  const movingX = [left + rawOffset.x, (left + right) / 2 + rawOffset.x, right + rawOffset.x]
  const movingY = [top + rawOffset.y, (top + bottom) / 2 + rawOffset.y, bottom + rawOffset.y]

  let bestXDelta: number | undefined
  let bestXGuide: number | undefined
  let bestYDelta: number | undefined
  let bestYGuide: number | undefined

  context.targets.forEach(({ x: targetsX, y: targetsY }) => {
    movingX.forEach((value, anchorIndex) => {
      const target = targetsX[anchorIndex]
      const delta = target - value
      if (Math.abs(delta) <= threshold
        && (bestXDelta === undefined || Math.abs(delta) < Math.abs(bestXDelta))) {
        bestXDelta = delta
        bestXGuide = target
      }
    })
    movingY.forEach((value, anchorIndex) => {
      const target = targetsY[anchorIndex]
      const delta = target - value
      if (Math.abs(delta) <= threshold
        && (bestYDelta === undefined || Math.abs(delta) < Math.abs(bestYDelta))) {
        bestYDelta = delta
        bestYGuide = target
      }
    })
  })

  return {
    offset: { x: rawOffset.x + (bestXDelta || 0), y: rawOffset.y + (bestYDelta || 0) },
    guides: { vertical: bestXGuide, horizontal: bestYGuide },
  }
}

/** 网格吸附：吸的是**偏移量**（BeefTV 同款），多选拖动时相对位置不会被网格打散 */
export function snapCanvasOffsetToGrid(
  offset: Position2,
  anchor: Position2,
  gridSize: number,
): Position2 {
  return {
    x: Math.round((anchor.x + offset.x) / gridSize) * gridSize - anchor.x,
    y: Math.round((anchor.y + offset.y) / gridSize) * gridSize - anchor.y,
  }
}

/** 尺寸来源的优先级：DOM 实测 > node.measured > data 宽高。
 *  ⚠️ 实测偏差（用户 2026-10-21「对齐还差一点完整对齐」）：`data.width/height`
 *     不可靠 ——① 文本节点历史上根本没存（为 0，组件回落成默认 320×210）；
 *        ② 根元素是 `minHeight`，内容撑高 + 边框会让**实际**比 data 高 0.6~1.1px。
 *     用 data 算底边 → 参考线画在「理论底边」，节点实体差那 1px，就是肉眼看到的「差一点」。 */
export interface SizeProbe {
  width?: number | null
  height?: number | null
}

/** 选出可信的节点宽高：优先 DOM 实测，其次 measured，最后 data。 */
export function resolveNodeSize(
  node: { width?: number; height?: number },
  dom: SizeProbe | null | undefined,
): { width: number; height: number } {
  const dw = dom?.width ?? 0
  const dh = dom?.height ?? 0
  return {
    width: dw > 0.5 ? dw : (node.width || 0),
    height: dh > 0.5 ? dh : (node.height || 0),
  }
}
