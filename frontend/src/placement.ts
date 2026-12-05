// 新建节点时的落点计算。两个入口各用各的函数，**别混用**：
//   · placeAtAnchor —— 位置由用户指定（右键菜单 / 双击空白 / 从左侧栏拖入）。
//     以用户点的那个点为准，只在被占住时才做最小挪动。「点哪生成在哪」。
//   · findFreeSpot —— 位置由程序推算（框选菜单在选区右侧新建、✨ 生成结果新建节点）。
//     优先不重叠、且落在用户看得见的范围内。
// 供 Editor 与 nodes.tsx 共用。
import type { Node } from '@xyflow/react'

/** 节点之间保留的最小间距（flow 单位） */
export const NODE_GAP = 48

/** 落在视口内时，与视口边缘保留的空隙 */
const VIEW_PAD = 24

export interface Rect { x: number; y: number; w: number; h: number }

/** 当前可见区域（flow 坐标） */
export type ViewRect = Rect

/**
 * 由 React Flow 的 viewport（{x,y,zoom}，屏幕位移/缩放）换算成 flow 坐标下的可视矩形。
 * 直接读 `.react-flow` 容器的尺寸，拿不到时返回 undefined（调用方退回原来的行为）。
 */
export function currentViewRect(
  viewport: { x: number; y: number; zoom: number } | null | undefined,
): ViewRect | undefined {
  if (!viewport || typeof document === 'undefined') return undefined
  const el = document.querySelector('.react-flow') as HTMLElement | null
  if (!el || !el.clientWidth || !el.clientHeight) return undefined
  const z = viewport.zoom || 1
  return {
    x: -viewport.x / z,
    y: -viewport.y / z,
    w: el.clientWidth / z,
    h: el.clientHeight / z,
  }
}

/** 矩形是否落在可视区域内；节点比视口还大时（缩得很小）退化为「中心可见即可」 */
function insideView(r: Rect, view?: ViewRect, pad = 0): boolean {
  if (!view) return true
  const fitsW = r.w + pad * 2 <= view.w
  const fitsH = r.h + pad * 2 <= view.h
  const xOK = fitsW
    ? r.x >= view.x + pad && r.x + r.w <= view.x + view.w - pad
    : r.x + r.w / 2 >= view.x && r.x + r.w / 2 <= view.x + view.w
  const yOK = fitsH
    ? r.y >= view.y + pad && r.y + r.h <= view.y + view.h - pad
    : r.y + r.h / 2 >= view.y && r.y + r.h / 2 <= view.y + view.h
  return xOK && yOK
}

/** 节点尺寸兜底估计（DOM 测不到时用，按类型给一个偏大的值更安全） */
export const DEFAULT_SIZE: Record<string, { w: number; h: number }> = {
  // LibTV 实测值（用户分别在 100% / 50% 缩放下量得，两组数据互为倍数验证）：
  //   文本 348.67×348.67   脚本 348.67×348.67
  //   图片 620.67×348.67   视频 620.67×348.67
  // 即「350px 基础网格」+「精确 16:9 宽节点」（620.67/348.67 = 1.780）。
  // 文本节点：默认 1:1 方形；进入编辑态时高度按 16:9 收窄（宽度不变，见 nodes.tsx）
  /* ⚠️⚠️ **基准网格 350**（2026-10-22 用 CDP 接管登录态在 LibTV 实测）：
       文本 350×350、脚本 350×350、视频 622×350，
       图片**高度固定 350、宽度 = 350 × 图片自身比例**（4:3 图 → 469、3:2 图 → 525）。
     原来写 320/326，导致所有节点都比 LibTV 小一圈（这正是「节点偏小」的主因之一）。
     宽度也一并对齐：16:9 的视频/图片 = 350 × 16/9 ≈ 622。 */
  text: { w: 350, h: 350 },
  script: { w: 350, h: 350 },
  image: { w: 622, h: 350 },
  // 批量创作表：1280×560（宽表格，见 BatchTableNode）
  'batch-table': { w: 1280, h: 560 },
  // ⚠️ 视频必须是**精确 16:9**：空节点（还没生成视频）没有素材撑高度，
  //    卡片高度完全由这个值决定。580/16*9 = 326.25，取 326。
  //    以前写 320（= 1.81）且新建时**根本没写进 data**，空节点高度被内容撑成
  //    ~234 → 用户看到的是「一张扁扁的、不是 16:9 的空卡」。
  video: { w: 622, h: 350 },
  // 音频：LibTV 未提供实测值，按同一网格推断（宽 1 格、高半格）
  // 音频：与文本/脚本一致，同为 1:1 正方形（用户确认）
  audio: { w: 320, h: 320 },
}

/**
 * 取节点在 flow 坐标系下的矩形。
 * 优先用 DOM 实测（能拿到真实高度，包括展开的生成面板），否则退回 data 或按类型估计。
 */
export function nodeRect(n: Node, zoom = 1): Rect {
  const fallback = DEFAULT_SIZE[(n.type as string) || 'text'] || { w: 280, h: 160 }
  let w = (n.data?.width as number) || fallback.w
  let h = (n.data?.height as number) || fallback.h
  if (typeof document !== 'undefined') {
    const el = document.querySelector(`.react-flow__node[data-id="${n.id}"]`) as HTMLElement | null
    if (el && el.offsetWidth > 0) {
      /* ⚠️ 口径统一（用户 2026-10-21）：节点标题 `.node-title` 是**绝对定位在卡片上方**的
         （top ≈ 卡片顶 −20px）。用外框 `.react-flow__node` 量，不同节点类型包含的区域
         不一样 → 「一键整理」排出来的行有时按标题对齐、有时按卡片对齐。
         ✅ 统一取**图形卡片**（.node-body → .canvas-node → 外框），和拖动时的参考线一致。 */
      const body = el.querySelector('.node-body') as HTMLElement | null
      const card = el.querySelector('.canvas-node') as HTMLElement | null
      const target = (body && body.offsetHeight > 0) ? body
        : (card && card.offsetHeight > 0) ? card : el
      w = target.offsetWidth / (zoom || 1)
      h = target.offsetHeight / (zoom || 1)
    }
  }
  return { x: n.position.x, y: n.position.y, w, h }
}

/** 一组节点的整体包围盒 */
export function nodesBounds(nodes: Node[], zoom = 1): Rect | null {
  if (!nodes.length) return null
  const rects = nodes.map((n) => nodeRect(n, zoom))
  const x = Math.min(...rects.map((r) => r.x))
  const y = Math.min(...rects.map((r) => r.y))
  const right = Math.max(...rects.map((r) => r.x + r.w))
  const bottom = Math.max(...rects.map((r) => r.y + r.h))
  return { x, y, w: right - x, h: bottom - y }
}

/**
 * 找一个「不与任何已有节点重叠」的落点，并让它尽量靠近锚点、且落在当前可视区域内。
 *
 * 三级策略（越靠前越优先）：
 *  ① 锚点附近（同一行向右推进 → 整行不行再向下换行）且**完整落在视口内** —— 最理想；
 *  ② 视口内离锚点最近的空位 —— 当锚点在视口外时用它，保证「用户看得见」；
 *     用户在看左边就不会把新节点丢到右边视口外去；
 *  ③ 锚点附近不重叠的位置 —— 视口内实在塞不下时的兜底。
 *
 * @param view 当前可视区域（flow 坐标），由 currentViewRect() 得到；不传则退化为纯「不重叠」
 */
export function findFreeSpot(
  nodes: Node[],
  anchor: { x: number; y: number },
  size: { w: number; h: number },
  zoom = 1,
  view?: ViewRect,
): { x: number; y: number } {
  const rects = nodes.map((n) => nodeRect(n, zoom))
  // 要求新节点与每个已有节点在横纵两个方向都留出 NODE_GAP 的空隙
  const collides = (x: number, y: number) =>
    rects.some((b) =>
      x < b.x + b.w + NODE_GAP && x + size.w + NODE_GAP > b.x &&
      y < b.y + b.h + NODE_GAP && y + size.h + NODE_GAP > b.y)
  const free = (x: number, y: number) => !collides(x, y)
  // 探测步长取节点尺寸的 55% 左右（而不是「一整个节点宽 + 间距」）：
  // 首选位置被占用时也只小步挪动，新节点因此仍然贴近来源节点，不会被推到很远。
  const stepX = Math.max(72, Math.round(size.w * 0.55))
  const stepY = Math.max(72, Math.round(size.h * 0.55))

  // 锚点附近的候选（先向右，再换行向下）
  const anchorCand: { x: number; y: number }[] = []
  for (let row = 0; row < 14; row++) {
    for (let col = 0; col < 20; col++) {
      anchorCand.push({
        x: Math.round(anchor.x + col * stepX),
        y: Math.round(anchor.y + row * stepY),
      })
    }
  }

  // ① 锚点附近 + 视口内
  if (view) {
    const hit = anchorCand.find(
      (c) => free(c.x, c.y) && insideView({ ...c, ...size }, view))
    if (hit) return hit
  } else {
    const hit = anchorCand.find((c) => free(c.x, c.y))
    if (hit) return hit
  }

  // ② 视口内离锚点最近的空位（保证用户能看见新节点出现在自己正在看的这一侧）
  if (view) {
    // 只生成「完整落在视口内」的候选，避免选到贴着边缘却露出视口的位置
    const maxCol = Math.min(19, Math.max(0, Math.floor((view.w - VIEW_PAD * 2 - size.w) / stepX)))
    const maxRow = Math.min(13, Math.max(0, Math.floor((view.h - VIEW_PAD * 2 - size.h) / stepY)))
    const inView: { x: number; y: number }[] = []
    for (let row = 0; row <= maxRow; row++) {
      for (let col = 0; col <= maxCol; col++) {
        inView.push({
          x: Math.round(view.x + VIEW_PAD + col * stepX),
          y: Math.round(view.y + VIEW_PAD + row * stepY),
        })
      }
    }
    // 按到锚点的距离排序：源节点在视口右侧外时，就会挑视口内最靠右的空位
    const dist2 = (c: { x: number; y: number }) =>
      (c.x - anchor.x) ** 2 + (c.y - anchor.y) ** 2
    inView.sort((a, b) => dist2(a) - dist2(b))
    const hit = inView.find(
      (c) => free(c.x, c.y) && insideView({ ...c, ...size }, view, VIEW_PAD))
    if (hit) return hit
    const loose = inView.find((c) => free(c.x, c.y))
    if (loose) return loose
  }

  // ③ 视口内实在塞不下：紧贴视口右侧外找位置 —— 用户稍微平移就能看到，比丢到远处好
  if (view) {
    const baseX = Math.round(view.x + view.w + VIEW_PAD)
    const baseY = Math.round(view.y + VIEW_PAD)
    for (let row = 0; row < 14; row++) {
      for (let col = 0; col < 12; col++) {
        const x = baseX + col * stepX
        const y = baseY + row * stepY
        if (free(x, y)) return { x, y }
      }
    }
  }

  // ④ 最后兜底：锚点附近只要不重叠就行（可能在视口外）
  const fallback = anchorCand.find((c) => free(c.x, c.y))
  return fallback || { x: Math.round(anchor.x + 12 * stepX), y: Math.round(anchor.y) }
}

/** 「用户指定落点」时向外找空位的步长与圈数（flow 单位）
 *  ⚠️ 步长必须是 **GRID_SIZE(16) 的整数倍**（这里 48 = 3×16），
 *     否则避让后的落点会掉出网格线 → 「右键建节点有时在网格上、有时不在」。
 *     （2026-10-25 修右键建节点落点时发现） */
const ANCHOR_STEP = 48
const ANCHOR_RINGS = 6

/**
 * 把节点放在**用户明确指定的那个点**上（右键菜单 / 双击空白 / 从左侧栏拖入 / 视口中心）。
 *
 * 与 findFreeSpot 的区别（这就是「点这里却生成在别处」的根源）：
 *   findFreeSpot 的候选步长是「节点宽/高的 55%」（视频节点 580×320 → 横向 319px），
 *   而且候选还要求**完整落在视口内**。于是只要锚点被判定「与已有节点挨得太近」
 *   或「贴着视口边缘」，节点就会被丢到几百像素外的候选点上 —— 用户看到的就是
 *   「我在空白处右键，节点却出现在屏幕另一边」。
 *
 * 而这些入口的位置是用户自己给的，必须以锚点为准：
 *   ① 锚点可用 → **原地放置**。刻意不因为「超出视口」而挪动：点在哪就在哪，
 *      超出屏幕的部分平移一下就能看到，比瞬移更好预期；
 *   ② 锚点被已有节点占住（贴着节点点、或在两个节点的缝里点）→ 以 40px 为步长
 *      向外绕圈，取**最近**的空位（最多 6 圈 ≈ 240px），只做最小必要的挪动；
 *   ③ 一圈圈都找不到 → 仍然按锚点原地放置（宁可轻微重叠，也不违背指定位置）。
 *
 * @param zoom 当前缩放（只影响对已有节点的尺寸测量，不影响锚点本身）
 */
export function placeAtAnchor(
  nodes: Node[],
  anchor: { x: number; y: number },
  size: { w: number; h: number },
  zoom = 1,
  /** ⚠️ exact=true = **精确落在 anchor，不做重叠避让**。
   *  「在节点下方创建节点」用它：那个位置是用户特意指定的
   *  （源节点正下方 + 间隙），避让逻辑会认为"被占住"、把新节点又推开几十 px
   *  （实测被推到 95px 外，用户要的是紧挨着下方 24px）。 */
  exact = false,
): { x: number; y: number } {
  const base = { x: Math.round(anchor.x), y: Math.round(anchor.y) }
  if (exact) return base
  const rects = nodes.map((n) => nodeRect(n, zoom))
  // 与 findFreeSpot 同一套判定：与每个已有节点在横纵两个方向都留出 NODE_GAP
  const collides = (x: number, y: number) =>
    rects.some((b) =>
      x < b.x + b.w + NODE_GAP && x + size.w + NODE_GAP > b.x &&
      y < b.y + b.h + NODE_GAP && y + size.h + NODE_GAP > b.y)

  // ① 锚点本身可用 → 原地放置（不看视口，保证「点哪生成在哪」）
  if (!collides(base.x, base.y)) return base

  // ② 逐圈向外找最近的空位：同圈内按到锚点的真实距离排序，
  //    距离相同再按「先上下、后左右、最后斜向」的曼哈顿距离打破平局，
  //    这样挪动方向稳定、可预期（不会这次往右下次往下）
  const cands: { x: number; y: number }[] = []
  for (let r = 1; r <= ANCHOR_RINGS; r++) {
    for (let dx = -r; dx <= r; dx++) {
      for (let dy = -r; dy <= r; dy++) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) !== r) continue   // 只取当前这一圈
        cands.push({ x: base.x + dx * ANCHOR_STEP, y: base.y + dy * ANCHOR_STEP })
      }
    }
  }
  cands.sort((a, b) => {
    const da = (a.x - base.x) ** 2 + (a.y - base.y) ** 2
    const db = (b.x - base.x) ** 2 + (b.y - base.y) ** 2
    if (da !== db) return da - db
    return (Math.abs(a.x - base.x) + Math.abs(a.y - base.y))
         - (Math.abs(b.x - base.x) + Math.abs(b.y - base.y))
  })
  // ③ 找不到空位也认锚点，不做「挪到视口另一边」这种违背用户意图的事
  return cands.find((c) => !collides(c.x, c.y)) || base
}
