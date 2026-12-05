/**
 * 连线流光（彗星）+ 交互（观感对齐 LibTV）。
 *
 * ⚠️⚠️ 2026-07-21 重写：**运动方式换成了 SVG 原生 `animateMotion`**，
 *   思路取自两个 GitHub 项目（只提取思路，不改它们）：
 *
 *   **vercel/ai-elements**（`packages/elements/src/edge.tsx` 的 `Edge.Animated`）
 *      —— 用 `<circle>` + `<animateMotion path={edgePath} repeatCount="indefinite" />`
 *      让光点**由 SVG 自己**沿路径精确推着走（纯色圆，不用渐变）。
 *
 *   为什么不用原来的 dasharray 方案了：
 *   原来靠「strokeDasharray + strokeDashoffset + @keyframes」**近似**光带位置，
 *   路径一长一短就对不上；光晕还得单独写一套 dasharray 去追 → 永远差半拍
 *   （用户报过「光晕没有跟上蓝色条」，调了好几轮都只是治标）。
 *   现在光点与光晕**共用同一条 path + 同一个 animateMotion** → 永远重合。
 *
 *   原来的 9 段虚线彗尾（COMET_SEGMENTS）与配套 CSS 已全部删除；
 *   新彗尾是 3 个实心圆 + `begin` 逐个延迟（0 / 0.16 / 0.32s）形成拖尾。
 *
 * ⚠️⚠️ 交互层（第二轮重构，根治「鼠标停在线上粒子时有时无」）：
 *  原来的状态设计有两个致命缺陷：
 *
 *  【缺陷 1】流动只有一个开关 `flowPlay`，被三个来源同时写：
 *      Editor 的「点空白 stopFlow」「生成完成 stopFlowAll」
 *      ↔ FlowEdge 的「hover startFlow」「点击锁定」
 *    任何一方写 off 就把线停了 —— 表现为鼠标明明停在线上，粒子却时有时无。
 *    ✅ 现在拆成**两个来源**，最终播放 = 显式 ∪ 自动，互不干扰：
 *        flowManual（Editor 显式控制：新建/生成中/点空白）
 *        flowAuto  （FlowEdge 自动控制：hover 或 锁定）
 *
 *  【缺陷 2】剪刀计时器写在**每条边的 mousemove** 里：
 *      clearTimeout(timer); if (near) timer = setTimeout(显示, 1000)
 *    鼠标每移动 1px 就重置一次 → 「停留 1 秒」永远计不满 → 剪刀时有时无。
 *    ✅ 现在计时器**模块级唯一**，只在「切换到另一条边」或「离开所有线」时重置。
 *
 *  另外 hover 判定也从组件 useState 提到模块级 `hoverDist`：
 *  FlowEdge 会被 React Flow 反复重挂载（点选/拖节点都会换 edges 数组），
 *  组件内 state 复位 → 刚判定的 hover 丢失、且没人再去触发恢复（鼠标不动时）。
 */
import { memo, useCallback, useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import { BaseEdge, getBezierPath, type EdgeProps } from '@xyflow/react'
import { Scissors } from 'lucide-react'

/* ── 彗尾：3 个圆 + animateMotion 延迟（思路取自 vercel/ai-elements）──────
   原来用 9 段 dasharray 虚线模拟彗尾 → 位置靠 dashoffset 近似，
   路径一长一短就和光晕错位。现在改成**几个实心圆沿同一条路径走**，
   用 animateMotion 的 begin 逐个延迟形成拖尾 —— 由 SVG 精确计算，永远同步。 */
/* ── 流光：一条**粗圆头亮条** + 一段拖尾 ───────────────────────────────
   观感基准 = LibTV 实测（把用户给的参考图放大 4 倍逐像素量过）：
     · 底线：很细的浅灰白线
     · **一条粗的蓝色亮条**（约 50px 长、5px 粗、圆头）沿线滑过
     · 亮条外面罩一层**柔蓝光晕**（更宽、更淡）
   ⚠️ 不是"小圆点"！之前用圆点做出来用户嫌「效果太差了」。
   ⚠️ 这里写**色值**而不是 FLOW_CONFIG.color：COMET_TAIL 定义在 FLOW_CONFIG 之前，
      引用会报 TS2448（used before its declaration）。 */
const STREAK = {
  /** 亮条长度（px，沿线方向） */
  length: 52,
  /** 亮条粗细（垂直于线的方向） */
  width: 5,
  /** 亮条颜色 —— LibTV 参考图实测 **rgb(130,187,240)**（别自己发挥，要一模一样） */
  color: '#82bbf0',
  /** 拖尾：更短更淡的一条 */
  tailLength: 22,
  tailWidth: 3.4,
  tailOpacity: 0.5,
  /** 拖尾延迟（秒）—— 跟在亮条后面 */
  tailDelay: 0.18,
  /** 光晕：更宽、更淡 */
  glowWidth: 15,
  glowOpacity: 0.3,
}

/* ── 可配置参数 ──────────────────────────────────────────────────────── */
export const FLOW_CONFIG = {
  /** ⚠️⚠️ 粒子沿线的**速度（px/秒）**—— 拖拽牵线 与 已建连线**共用同一个值**。
   *  用户 2026-10-21：「流动效果跟牵线效果不一致」「流动速度特别慢」。
   *  之前两边各有一套参数（牵线 420px/3.2s ≈ 131px/s；已建连线 446px/2.1s ≈ 212px/s，
   *  而且我还把 reduced-motion 放慢到 6s ≈ 74px/s），肉眼一比就是「两种不同的动效」。
   *  ✅ 现在只有这一个速度，两处都由 <FlowParticles> 渲染，物理上不可能再分叉。
   *
   *  ⚠️ 2026-10-21 用户又报「流动速度太快」：205 → **110** px/秒（约慢 1.9倍）。
   *     这是一次到位的中速：沿线走完100px 约 0.9s，能看清每颗粒子的走向；
   *     太快时三颗粒子连成一条实线、像电流，看不出「在流动」。
   *     只想调这一个数即可，牵线/已建连线/reduced-motion 全都跟着变。 */
  speed: 110,
  /** ⚠️ 速度随线长变化的**基准弧长（px）**：这条长度的线恰好用 `speed`。
   *  实际速度 = speed × (弧长 / refLength)，再夹到 [minSpeed, maxSpeed]。 */
  refLength: 420,
  /** 速度下限（px/秒）：短线别快到「一闪而过」 */
  minSpeed: 55,
  /** 速度上限（px/秒）：长线别快到「看不清是流光」 */
  maxSpeed: 340,
  /** 粒子亮段长度（px，沿线方向）—— 用像素不用百分比：
   *  百分比会随线长变化，拖拽期（线短）粒子长、已创建连线（线长）粒子短，两边对不齐。 */
  size: 52,
  /** 长线的基准周期（px，dasharray 之和）。短线会按实际弧长收缩（见 FlowParticles）。 */
  spacing: 420,
  /** 同一条线上并排跑几颗粒子的**上限** —— ⚠️ 实际颗数按线长算：
   *  `count = clamp(round(cycle / particleGap), minCount, maxCount)`（见 FlowParticles）。
   *  短线会自动少放、长线多放，间距才均匀。 */
  maxCount: 6,
  /** 目标粒子间距（px）：相邻两颗亮段之间留多少。颗数由它反推。 */
  particleGap: 260,
  /** 颗数下限（短线至少 2 颗，否则看不出「在流」） */
  minCount: 2,
  /** 光带颜色（淡蓝）—— 与牵线粒子同色，两处必须一致 */
  color: '#4cc2ff',
  /** 线条粗细 —— 拖拽期与已创建连线共用此值。
   *  ⚠️ 用户 2026-10-20 对比 LibTV：原来 3 偏粗，LibTV 的线是**安静的细线**，
   *     亮的是"走过去的那道光"，不是线本身 → 收到 2。 */
  strokeWidth: 2,
  /** 粒子粗细（垂直于线的方向） */
  particleWidth: 3,
  /** 两端各延长多少像素，让线贴到节点边缘 */
  endGap: 5,
  /** 连线本体颜色 —— LibTV 参考图实测 **rgb(192, 200, 208)**。
   *  ⚠️⚠️ 之前写成 `rgba(170,188,206,.62)`：色值对了但**带了 0.62 透明度**，
   *     在深色画布上合成后只剩 ~rgb(107,119,130) → 底线看着是暗灰，
   *     和 LibTV 那条**亮白线**差了一大截（并排一比就露馅了）。
   *  ✅ 照抄实测值、不加透明度。 */
  lineColor: 'rgb(192, 200, 208)',
  /** 光晕颜色：整条线外围的蓝光 */
  glowColor: 'rgba(76, 194, 255, .55)',
  /** 光晕不透明度（整体压低，避免变成一根发亮的管子） */
  glowOpacity: 0.5,
}

/**
 * **流光粒子**（拖拽牵线 与 已建连线共用的唯一实现）。
 *
 * ⚠️⚠️ 为什么要抽成一个组件（用户 2026-10-21「流动效果跟牵线效果不一致」）：
 *   原来两处各写一份：牵线是「3 颗 3px 实心蓝粒子 + 3.2s」，
 *   已建连线是「一条 18/26 虚线 + 单个渐变彗星 + 光晕 + 1.25s/2.1s」。
 *   于是同一条线，拉着的时候是一种动效，松手之后变成另一种，速度和质感全都不一样。
 *   ✅ 现在两边都渲染本组件 → 同一套 dasharray、同一个数、同一个速度。
 *
 * 周期 `cycle` 按**路径实际弧长**收缩（关键）：
 *   - 短线（节点挨得近时常见 100~150px）：cycle 收到 ~(len+dash)，否则粒子走完线就
 *     **移出路径**，接下来大半个周期里整条线一点光都没有 → 看起来「没流动」。
 *   - 动画位移 = cycle（用 CSS 变量 --cv-cycle 传进 keyframes），循环无缝、不跳帧。
 *
 * ⚠️⚠️ **长线必须钳住上限**（用户 2026-10-21 调慢速度时暴露）：
 *   原来 cycle = len + dash*1.2 对长线是灾难 —— 实测一条 3758px 的连线
 *   cycle=3820，三颗粒子间距 = cycle/3 = **1273px**，而每颗亮段只有 52px
 *   → 亮段只占 4%，线上稀稀拉拉三点光、像坏了���
 *   （速度调慢后 dur 拉到 34.7s，更凸显「几乎不动」）。
 *   ✅ 现在上限 = 3 个间距，每个间距不超过 520px（即 cycle ≤ 1560）：
 *      长线上粒子变成「密集流过」而不是「偶尔闪一下」，速度观感也更均匀。
 */
export function FlowParticles({ d, len }: { d: string; len?: number }) {
  const dash = FLOW_CONFIG.size
  /* 下限 150：太短的周期会让粒子跑得太快（像闪烁）。
     ⚠️ 上限用**颗数上限**× 每颗最大间距（= count × particleGap = 6×260 = 1560），
        与下面「颗数按 cycle/particleGap 反推」是自洽的：
        到上限时正好 count 颗、间距正好 particleGap。
        （原来写死 3×520=1560，数值一样但含义混着；现在语义对上了。） */
  const MAX_CYCLE = FLOW_CONFIG.maxCount * FLOW_CONFIG.particleGap
  const cycle = len && len > 0
    ? Math.min(Math.max(len + dash * 1.2, 150), MAX_CYCLE)
    : FLOW_CONFIG.spacing

  /* ⚠️⚠️ **速度随线长变化**（用户 2026-10-21）：「线越长流速越快，线越短流速越慢」。
     之前是 `dur = cycle / speed` —— 恒定速度（px/秒），
     长线因为 cycle 被钳到上限、时长被拉长到十几秒，看起来「几乎不动」；
     短线又因为 cycle 下限 150 被压得很短，一闪而过。
     ✅ 现在按**实际弧长**定速度：speed = speedBase × (len / REF_LEN)，再夹取到区间。
        · REF_LEN=420px 的线 →恰好是基准速度（当前手感）；
        · 线越长 → 速度线性提高（长线不再「爬」）；
        · 线越短 → 速度线性降低（短线不再「闪」）。
     ⚠️ 注意用的是**真实弧长 len**，不是被钳过的 cycle ——否则长线全被钳成
        同一个值、又变成「一样快」，就失去按长度区分的意义了。 */
  const arc = len && len > 0 ? len : FLOW_CONFIG.spacing
  const REF_LEN = FLOW_CONFIG.refLength
  const speed = Math.min(
    Math.max(FLOW_CONFIG.speed * (arc / REF_LEN), FLOW_CONFIG.minSpeed),
    FLOW_CONFIG.maxSpeed,
  )
  const dur = cycle / speed
  /* ⚠️⚠️ **粒子数量也随线长变化**（用户 2026-10-21 的延续要求）。
     原来写死 `FLOW_CONFIG.count = 3`：短线放3 颗挤成一团、长线放 3 颗又稀稀拉拉
     （间距 = cycle/3），两种都不对。
     ✅ 现在按「让相邻粒子间距大致均匀」来定数量：
        n = round(cycle / TARGET_GAP)，再夹到 [minCount, maxCount]。
        · TARGET_GAP=260px：间距小于它就多放一颗，大于它就少放一颗；
        · cycle 已经被钳在 ≤1560，所以最多6 颗，不会变成"满线都是光"。
        ⚠️ 数量变了，负延迟的错相公式要用**实际数量** i/n，
           否则第一颗和最后一颗的时间差不是周期的1/n（看起来首尾会"连一下"）。*/
  const TARGET_GAP = FLOW_CONFIG.particleGap
  const count = Math.max(
    FLOW_CONFIG.minCount,
    Math.min(FLOW_CONFIG.maxCount, Math.round(cycle / TARGET_GAP)),
  )
  const gap = Math.max(1, cycle - dash)
  return (
    <g className="cv-comet">
      {Array.from({ length: count }, (_, i) => (
        <path
          key={i}
          d={d}
          fill="none"
          stroke={FLOW_CONFIG.color}
          strokeWidth={FLOW_CONFIG.particleWidth}
          strokeDasharray={`${dash} ${gap}`}
          strokeLinecap="round"
          className="cv-flow-particle"
          style={{
            animationDuration: `${dur}s`,
            /* 负延迟把各颗粒子错开相位 → 看起来是「一串光点在跑」而不是一条平移的虚线。
               ⚠️ 分母必须是**实际颗数count**，不能用 FLOW_CONFIG.count ——
               数量现在是随线长变的，用错相公式会让首尾两颗的时间差不是周期的 1/n
               （循环时首尾会"连一下"）。*/
            animationDelay: `${-(dur * i) / count}s`,
            ['--cv-cycle' as string]: `${cycle}px`,
          } as React.CSSProperties}
        />
      ))}
    </g>
  )
}

/* ══ 状态层：播放 = 显式(manual) ∪ 自动(auto) ══════════════════════════ */

const flowManual = new Set<string>()   // Editor 显式控制
const flowAuto = new Set<string>()     // hover / 锁定 自动控制
const flowPlay = new Set<string>()     // 实际播放（= 两者并集）
const flowSubs = new Set<() => void>()

/** 同步某条边的播放态。⚠️ 模块级 Set 改动不会触发 React 重渲染，必须主动通知。 */
function syncFlow(id: string) {
  const on = flowManual.has(id) || flowAuto.has(id)
  if (on === flowPlay.has(id)) return
  if (on) flowPlay.add(id)
  else flowPlay.delete(id)
  flowSubs.forEach((fn) => fn())
}

/** 自动来源开关（hover / 锁定）—— 幂等，无变化不触发重渲染 */
function setAutoFlow(id: string, on: boolean) {
  const has = flowAuto.has(id)
  if (has === on) return
  if (on) flowAuto.add(id)
  else flowAuto.delete(id)
  syncFlow(id)
}

/** 显式来源开关（Editor 调用） */
export function startFlow(edgeId: string) { flowManual.add(edgeId); syncFlow(edgeId) }
export function stopFlow(edgeId: string) { flowManual.delete(edgeId); syncFlow(edgeId) }
export function startFlowAll(ids: string[]) { ids.forEach(startFlow) }
export function stopFlowAll(ids: string[]) { ids.forEach(stopFlow) }
/** 别名：常驻模式下「播一次」就是「一直播」 */
export const playFlow = startFlow

/** 订阅播放状态（组件重挂载时能立刻读到当前值） */
export function useFlowState(edgeId: string): boolean {
  const [on, setOn] = useState(() => flowPlay.has(edgeId))
  useEffect(() => {
    const sync = () => setOn(flowPlay.has(edgeId))
    flowSubs.add(sync)
    sync()
    return () => { flowSubs.delete(sync) }
  }, [edgeId])
  return on
}

/* ══ hover 几何 ═══════════════════════════════════════════════════════ */

const HOVER_RADIUS = 14        // 鼠标离线多远算「靠近」（屏幕 px）
/** 离开判定半径 —— 比进入更大的**滞回**。
 *  ⚠️ 用户 2026-10-21 报「鼠标靠近不流动」：原来进出同一个 14px 阈值，
 *    鼠标压着线边缘轻微抖动（亚像素）就会在「靠近/不靠近」之间反复翻转
 *    → 粒子一闪一闪，看起来就是「不动」。
 *    现在进入看 14px、离开看 24px，中间 10px 是缓冲区，绝不抖。 */
const HOVER_LEAVE_RADIUS = 24
/** 点击判定半径（屏幕 px）—— 比 hover 略宽：点击比悬停更粗鲁，
 *  且线常被节点的端口圆点盖住 → 需要更宽的容错。 */
const CLICK_RADIUS = 18
const SCISSOR_DELAY = 1000     // 停留多久浮出剪刀（ms）—— 用户要求 1 秒
/** 剪刀按钮相对光标的偏移（右下）。
 *  ⚠️⚠️ 原来是 `left = x-15, top = y-15`，按钮**中心正好压在光标下**。
 *    用户停在线上 1 秒（很自然）→ 剪刀浮出 → 他接着点线上那个位置想「让线流动」
 *    → 实际点到的是剪刀 → **连线被剪断**。
 *    实测连续点击 4 次，一个画布的 4 条连线全被剪掉 —— 这是「点击线不流动」
 *    最直接的原因。改成右下偏移后，光标位置命中的永远是线本身。 */
const SCISSOR_DX = 18
const SCISSOR_DY = 16

/** 每条边到鼠标的最近屏幕距离。⚠️ 模块级，不能放组件 state：
 *  FlowEdge 会被 React Flow 重挂载，组件内 state 复位后就再也恢复不了
 *  （鼠标不动时没有新 mousemove 去重新判定 → 粒子「静默丢失」）。 */
const hoverDist = new Map<string, number>()

/** 鼠标是否在这条线附近（带滞回：已激活的边要退到 HOVER_LEAVE_RADIUS 才算离开） */
function isNear(id: string) {
  const d = hoverDist.get(id) ?? Infinity
  return d <= (flowAuto.has(id) ? HOVER_LEAVE_RADIUS : HOVER_RADIUS)
}
/** 当前鼠标所在的那条线（取最近的），用于点击分发 / 剪刀归属 */
function currentHovered(): string | null {
  let best: string | null = null
  let bd = HOVER_RADIUS
  hoverDist.forEach((d, id) => { if (d < bd) { bd = d; best = id } })
  return best
}

/**
 * 找出「鼠标点到的那个元素」属于哪条边。
 *
 * ⚠️⚠️ **不能只看「附近最近的边」**（用户 2026-10-21 报「点击线没有流动」）：
 *   画布上连线密集时，「点空白」的位置可能离某条边只有几像素
 *   （线的贝塞尔曲线会飘到节点之间）。用「最近边」判定 →
 *   点空白被当成「点那条线」→ 锁定了一条用户没点的线，
 *   同时用户真正点的那条线**没被锁定** → 「点击线没有流动效果」。
 * ✅ 正确做法：走 DOM —— `elementFromPoint` 拿到的元素，
 *    找它所属的 `.react-flow__edge` 容器 → 反查那条边的 id。
 *    React Flow 给每个 edge 容器加了 `data-id`。
 */
function edgeIdAtPoint(cx: number, cy: number): string | null {
  const el = document.elementFromPoint(cx, cy) as HTMLElement | null
  if (!el) return null
  // 点在我们自己画的透明参照线上 → 它的父级就是 .react-flow__edge
  const g = el.closest?.('.react-flow__edge') as HTMLElement | null
  if (!g) return null
  return g.getAttribute('data-id')
}

/**
 * 现场算出「离点击点最近的那条边」（不限 mousemove 时算的 hoverDist）。
 *
 * ⚠️ 为什么需要它：节点的**端口圆点**（`.port-plus-dot`）的命中区向外伸 26px，
 *   常常把线盖住 → `elementFromPoint` 拿到的是端口而不是边
 *   → `edgeIdAtPoint()` 返回 null。
 *   此时只能靠几何距离判断「用户是不是想点这条线」。
 *   而 `currentHovered()` 依赖 mousemove 时缓存的 hoverDist —— 点击那一刻
 *   鼠标没动，缓存可能是别的边 → 锁错边。
 * ✅ 这里**当场**对所有边算距离，取真正最近的那条。
 */
function nearestEdgeTo(cx: number, cy: number, maxDist: number): string | null {
  let best: string | null = null
  let bd = maxDist
  edgePaths.forEach((_p, id) => {
    const d = distToPath(id, cx, cy)
    if (d < bd) { bd = d; best = id }
  })
  return best
}

/** 已点击锁定的边（放模块级：点线会让 React Flow 重建 edges → 组件重挂载） */
const edgeLocked = new Set<string>()

/** 根据「锁定 + hover」重算某条边的自动流动 */
function syncAutoByState(id: string) {
  setAutoFlow(id, isNear(id) || edgeLocked.has(id))
}

/** 切换锁定态，返回切换后的值 */
export function toggleEdgeLocked(edgeId: string): boolean {
  if (edgeLocked.has(edgeId)) edgeLocked.delete(edgeId)
  else edgeLocked.add(edgeId)
  syncAutoByState(edgeId)
  notifyInteract()
  return edgeLocked.has(edgeId)
}
/** 取消单条边的锁定（点空白 / 断线时用） */
export function unlockEdge(edgeId: string) {
  if (!edgeLocked.delete(edgeId)) return
  syncAutoByState(edgeId)
  notifyInteract()
}
/** 取消所有边的锁定（点空白时用） */
export function unlockAllEdges() {
  if (!edgeLocked.size) return
  const ids = [...edgeLocked]
  edgeLocked.clear()
  ids.forEach(syncAutoByState)
  notifyInteract()
}
/** 查询某条边是否被锁定 */
export function isEdgeLocked(edgeId: string) { return edgeLocked.has(edgeId) }

/* ══ 剪刀按钮（模块级唯一计时器）═══════════════════════════════════════ */

/** 计时满 1 秒后、显示剪刀的边 */
const scissorVisible = new Set<string>()
/** 计时归属的边（鼠标移到别的线上才重置计时） */
let scissorFor: string | null = null
let scissorTimer = 0
/** 鼠标当前位置。⚠️ 不进 React state —— 跟随鼠标每帧都变，
 *  走 state 会让所有 FlowEdge 每帧重渲染。改由 rAF 直接改 DOM style。 */
const scissorPos = { x: 0, y: 0 }
/** 剪刀按钮的**固定落点**（= 浮出那一刻的光标位置 + 右下偏移）。
 *  ⚠️⚠️ 按钮**不再跟着鼠标跑**：
 *    ① 跟着跑时它永远压在光标下 → 用户点「线」实际点到「剪刀」→ **误剪连线**；
 *    ② 固定下来后鼠标才追得上、点得到（跟随的话按钮会一路逃跑）。
 *  位置在「浮出」那一刻定格，鼠标移动不再重算。 */
const scissorAnchor = { x: -999, y: -999 }

function clearScissor() {
  if (scissorTimer) { window.clearTimeout(scissorTimer); scissorTimer = 0 }
  scissorFor = null
  if (scissorVisible.size) { scissorVisible.clear(); notifyInteract() }
}

/**
 * 切换计时归属。
 * ⚠️⚠️ **只有换边 / 离场才重置**，鼠标在同一条线上移动绝不重置
 *    —— 这正是原来「剪刀时有时无」的根因（每帧 clearTimeout + setTimeout）。
 */
function updateScissorFor(id: string | null) {
  if (id === scissorFor) return
  clearScissor()
  scissorFor = id
  if (!id) return
  scissorTimer = window.setTimeout(() => {
    scissorTimer = 0
    // 落点 = 浮出这一刻的光标 + 右下偏移（偏移量见 SCISSOR_DX / SCISSOR_DY 的说明）
    scissorAnchor.x = scissorPos.x + SCISSOR_DX
    scissorAnchor.y = scissorPos.y + SCISSOR_DY
    scissorVisible.add(id as string)
    notifyInteract()
  }, SCISSOR_DELAY)
}

/* ══ 交互订阅（hover/锁定/剪刀 的变化通知）════════════════════════════ */

const interactSubs = new Set<() => void>()
function notifyInteract() { interactSubs.forEach((fn) => fn()) }

/** 订阅交互态。因为都在模块级，组件重挂载后能立刻读到真实值。 */
function useEdgeInteract(edgeId: string) {
  const [, force] = useState(0)
  useEffect(() => {
    const fn = () => force((n) => n + 1)
    interactSubs.add(fn)
    return () => { interactSubs.delete(fn) }
  }, [])
  return {
    locked: edgeLocked.has(edgeId),
    showScissor: scissorVisible.has(edgeId),
  }
}

/* ══ 全局事件（整个应用只注册一次）═════════════════════════════════════ */

const edgePaths = new Map<string, SVGPathElement | null>()
let globalsBound = false
/** 最近一次已知的鼠标屏幕坐标。
 *  ⚠️ 必须记住：判定「是否靠近」只能在 mousemove 里做的话，
 *    **拖动画布平移后会永久丢失流动** —— 拖动时鼠标离线很远 → 关掉自动流动，
 *    松手后鼠标静止 → 再没有 mousemove → 永远不恢复（用户 2026-10-18 实测报过）。
 *    配合 `revalidateEdges()`（画布变换后调用）就能补上这一刀。 */
const lastMouse = { x: -1, y: -1, valid: false }

function ensureGlobals() {
  if (globalsBound) return
  globalsBound = true
  window.addEventListener('mousemove', onGlobalMove, { passive: true })
  window.addEventListener('pointerdown', onGlobalDown, true)
  // 兜底：滚动 / 窗口变化也会让几何失真
  window.addEventListener('scroll', revalidateEdges, true)
  window.addEventListener('resize', revalidateEdges)
}

/**
 * 点到 SVG path 的最近屏幕距离（px）。
 * 用 `getPointAtLength` 采样 + CTM 投影到屏幕，比 `isPointInStroke` 快且能取距离
 * （isPointInStroke 收的是 SVG 用户坐标，还要反算 CTM，只能得 0/1）。
 *
 * ⚠️⚠️ **采样数必须按路径长度自适应**（用户 2026-10-21 报「鼠标靠近没有流动」）：
 *   原来固定 32 段。采样点是**沿弧长均匀分布**的 → 相邻采样点的**弦长**
 *   ≈ 弧长/段数。路径越长、弦越长，采样点离真实曲线就越远。
 *   实测一条 3087px 的长曲线：鼠标**正好压在线上**（真实距离 0px），
 *   32 段采样算出的最近距离却是 **40px** → 超过 HOVER_RADIUS(14)
 *   → 判定「不靠近」→ 既没有流光，点击也落空（用户描述完全吻合）。
 * ✅ 改为：段数 = ceil(路径长度 / MAX_SAMPLE_GAP)，保证每段弧长 ≤ MAX_SAMPLE_GAP。
 *   这样采样点离曲线不超过 MAX_SAMPLE_GAP/2，判定误差被牢牢压住。
 */
function distToPath(id: string, cx: number, cy: number): number {
  const p = edgePaths.get(id)
  if (!p) return Infinity
  const r = p.getBoundingClientRect()
  // 粗筛：离包围盒（含描边）太远就不可能是「靠近」
  if (cx < r.left - 80 || cx > r.right + 80 || cy < r.top - 80 || cy > r.bottom + 80) return Infinity
  const m = p.getScreenCTM()
  const len = pathLen(id, p)
  if (!m || !len) return Infinity
  /* ⚠️ 段数按**屏幕长度**算（CTM 里有缩放）——用户缩放 0.5× 时，
   *    同样的路径在屏幕上的弦长只有一半，用用户坐标算会过度采样（无妨），
   *    但用屏幕长度算更准（少采样 = 更快）。这里用屏幕长度。 */
  const scale = Math.hypot(m.a, m.b) || 1
  const screenLen = len * scale
  const steps = Math.max(
    SAMPLES_MIN,
    Math.min(SAMPLES_MAX, Math.ceil(screenLen / MAX_SAMPLE_GAP)),
  )
  let best = Infinity
  for (let i = 0; i <= steps; i++) {
    const pt = p.getPointAtLength((len * i) / steps)
    const sx = m.a * pt.x + m.c * pt.y + m.e
    const sy = m.b * pt.x + m.d * pt.y + m.f
    const d = Math.hypot(sx - cx, sy - cy)
    if (d < best) { best = d; if (best <= 6) break }
  }
  return best
}
/** 采样段数下限（短路径够用，也保证不会退化成 0 段） */
const SAMPLES_MIN = 32
/** 采样段数上限（防止超长路径把每帧开销拖爆） */
const SAMPLES_MAX = 320
/** 相邻采样点的最大屏幕弧长（px）—— 决定判定精度：
 *  采样点离真实曲线最坏 ≈ 这个值的一半。取 8px → 最坏误差 4px，
 *  远小于 HOVER_RADIUS(14)，判定可靠。 */
const MAX_SAMPLE_GAP = 8
/** 路径长度缓存 —— getTotalLength 每帧调用会强制重算，长路径上开销明显。
 *  ⚠️ 用 edgeId 作 key（SVG path 的 `id` 属性通常是空字符串，用它会失效）。 */
const lenCache = new Map<string, number>()
function pathLen(id: string, p: SVGPathElement): number {
  let n = lenCache.get(id)
  if (n === undefined) {
    n = p.getTotalLength() || 0
    lenCache.set(id, n)
  }
  return n
}

/**
 * 用「最近一次鼠标位置」重算所有边的靠近状态。
 * ⚠️⚠️ 这是修「拖动画布后流动永久消失」的关键：
 *   画布平移/缩放后，线在屏幕上的位置全变了，但**鼠标没动**（没有 mousemove），
 *   只靠 onGlobalMove 判定的话状态会一直停在错误的值上。
 *   Editor 在 onMoveEnd（平移/缩放结束）时调用本函数补一刀。
 */
export function revalidateEdges() {
  if (!lastMouse.valid) return
  recomputeProximity()
  updateScissorFor(currentHovered())
}

/** 光标是不是在剪刀按钮（含外扩热区）上。
 *  ⚠️ 热区必须**外扩**：剪刀浮出在光标右下 18/16px，
 *     鼠标从线走过去的一两百毫秒里会**经过空白**（不在按钮矩形内），
 *     只判「是否压在按钮上」的话按钮会在半路消失 —— 实测就是这样永远点不到。
 *     外扩 16px 后，从「浮出点」到「按钮中心」的整条路径都在热区内。 */
const SCISSOR_PAD = 16
function nearScissor(x: number, y: number): boolean {
  const el = document.querySelector('.edge-scissor') as HTMLElement | null
  if (!el) return false
  const r = el.getBoundingClientRect()
  return x >= r.left - SCISSOR_PAD && x <= r.right + SCISSOR_PAD
      && y >= r.top - SCISSOR_PAD && y <= r.bottom + SCISSOR_PAD
}

function onGlobalMove(e: MouseEvent) {
  lastMouse.x = e.clientX
  lastMouse.y = e.clientY
  lastMouse.valid = true
  scissorPos.x = e.clientX
  scissorPos.y = e.clientY
  /* ⚠️ 光标在剪刀（含热区）附近 → **冻结**，不要把它清掉。
     剪刀浮出在光标右下 SCISSOR_DX/DY 处，用户要剪就得把鼠标移过去；
     若移过去的同时还按「是否靠近线」重新判定，鼠标一旦离开 HOVER_RADIUS
     剪刀就消失 —— 按钮永远点不到（这是上一版把按钮放光标正下方的真正原因）。
     只在**确实有剪刀显示**时才做这次矩形判定，平时零开销。 */
  if (scissorVisible.size && nearScissor(e.clientX, e.clientY)) return
  recomputeProximity()
  // 只有换边才重置剪刀计时
  updateScissorFor(currentHovered())
}

/** 用 lastMouse 重算每条边的距离并同步自动流动 */
function recomputeProximity() {
  edgePaths.forEach((_p, id) => {
    const d = distToPath(id, lastMouse.x, lastMouse.y)
    if (d === Infinity) hoverDist.delete(id)
    else hoverDist.set(id, d)
    syncAutoByState(id)
  })
}

function onGlobalDown(e: PointerEvent) {
  const cx = e.clientX, cy = e.clientY
  const t = document.elementFromPoint(cx, cy) as HTMLElement | null
  if (t?.closest('.edge-scissor')) return          // 点剪刀 → 按钮自己断线

  /* ① 优先：**鼠标点到的那个元素**属于哪条边，就锁哪条。
     ⚠️ 不能用「附近最近的边」来代替（用户 2026-10-21 报「点击线没有流动」）：
        连线密集时，点空白的位置可能离某条边只有几像素 →
        用「最近边」会锁错边（用户点的那条反而没锁）。
     React Flow 给每个 edge 容器加了 data-id = 边 id。 */
  const domId = edgeIdAtPoint(cx, cy)
  if (domId) {
    toggleEdgeLocked(domId)                        // 点线 → 锁定 / 解锁
    return
  }
  /* ② 兜底：点到的不是边（被节点的端口圆点/图片盖住了 —— 实测很常见），
     但鼠标确实贴着某条线 → 也算点线。
     ⚠️ 必须**当场**算距离（nearestEdgeTo），不能用 currentHovered()：
        那个依赖 mousemove 时缓存的 hoverDist，点击时鼠标没动、缓存可能是别的边。
     阈值用 CLICK_RADIUS(18)：比 hover 的 14 略宽（点击比悬停更粗鲁）。 */
  const nearId = nearestEdgeTo(cx, cy, CLICK_RADIUS)
  if (nearId) {
    toggleEdgeLocked(nearId)
    return
  }
  // 点别处 → 解除所有锁定（显式来源 manual 由 Editor 的 onPaneClick 负责清）
  const el = document.elementFromPoint(cx, cy)
  const onCanvas = !el || !!el.closest('.react-flow__pane, .react-flow__node, .react-flow__renderer')
  if (!onCanvas) return
  unlockAllEdges()
  clearScissor()
}

/* ══ 断线 ═════════════════════════════════════════════════════════════ */

export const CUT_EDGE_EVENT = 'edge:cut'
export function requestCutEdge(edgeId: string) {
  window.dispatchEvent(new CustomEvent(CUT_EDGE_EVENT, { detail: { id: edgeId } }))
}

/** 断线前的状态清理（锁定 / hover / 显式 / 计时全清） */
function purgeEdgeState(edgeId: string) {
  edgeLocked.delete(edgeId)
  hoverDist.delete(edgeId)
  scissorVisible.delete(edgeId)
  flowAuto.delete(edgeId)
  flowManual.delete(edgeId)
  syncFlow(edgeId)
  notifyInteract()
}

/* ══ 路径工具 ═════════════════════════════════════════════════════════ */

/**
 * 把贝塞尔路径的两端各延长 `by` 像素，让线真正贴到节点边缘。
 * 沿「首/末控制点的反方向」外推（控制点朝曲线内侧，取反才是朝外）。
 */
function extendPath(d: string, by: number): string {
  const m = d.match(
    /^M\s*([\d.-]+)[ ,]([\d.-]+)\s*C\s*([\d.-]+)[ ,]([\d.-]+)\s+([\d.-]+)[ ,]([\d.-]+)\s+([\d.-]+)[ ,]([\d.-]+)/)
  if (!m) return d
  const [x1, y1, c1x, c1y, c2x, c2y, x2, y2] = Array.from(m.slice(1), parseFloat)
  const sdx = x1 - c1x, sdy = y1 - c1y
  const sl = Math.hypot(sdx, sdy) || 1
  const edx = x2 - c2x, edy = y2 - c2y
  const el = Math.hypot(edx, edy) || 1
  return `M ${x1 + (sdx / sl) * by} ${y1 + (sdy / sl) * by} C ${c1x} ${c1y}, ${c2x} ${c2y}, ${x2 + (edx / el) * by} ${y2 + (edy / el) * by}`
}

/* ══ 组件 ═════════════════════════════════════════════════════════════ */

function FlowEdgeInner({
  id, sourceX, sourceY, targetX, targetY,
  sourcePosition, targetPosition, style, markerEnd,
}: EdgeProps) {
  const [edgePath] = getBezierPath({
    sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition,
  })
  /** 静态线与粒子必须用**同一条路径**，否则会看成两条线 */
  const flowPath = extendPath(edgePath, FLOW_CONFIG.endGap)

  /**
   * 这条线的实际弧长（SVG 用户坐标）。
   * ⚠️ 为什么要在 render 里量：粒子的周期 / dasharray **必须按弧长算**，
   *   否则短线在大部分周期里完全没有光点（见 FlowParticles 的说明）。
   *   用一个**游离的** `<path>` 元素量 `getTotalLength()` —— 不需要挂进 DOM，
   *   也不会触发 layout；useMemo 按 path 字符串缓存，只有线真的变了才重量。
   */
  const pathLen = useMemo(() => {
    try {
      const el = document.createElementNS('http://www.w3.org/2000/svg', 'path')
      el.setAttribute('d', flowPath)
      return el.getTotalLength() || 0
    } catch { return 0 }
  }, [flowPath])

  const playing = useFlowState(id)
  const { locked, showScissor } = useEdgeInteract(id)

  /** 透明加粗的「几何参照线」：只用来做距离判定，不承担点击
   *  （React Flow 自己会渲染一条 `.react-flow__edge-interaction` 在所有边之上）。 */
  const setPath = useCallback((el: SVGPathElement | null) => {
    if (el) edgePaths.set(id, el)
    else edgePaths.delete(id)
  }, [id])

  useEffect(() => {
    ensureGlobals()
    /* 挂载那一刻就用「最近一次鼠标位置」重算一次靠近态。
       ⚠️ `edgePaths` 是在 commit 阶段的 ref 回调里写入的，effect 一定晚于它；
       少了这一刀的话：鼠标**停在线上不动**、而这条边刚好这时才挂载
       （新建连线、切换画布、React Flow 重挂载）→ 没有任何 mousemove 来触发判定
       → 粒子一直不亮，用户会描述成「鼠标就靠在线边上，但完全不流动」。 */
    revalidateEdges()
    return () => {
      /* ⚠️⚠️ **重挂载 ≠ 真删除**（用户 2026-10-21 报「点击线没有流动效果」）：
       *   React Flow 选中一条边时会重建 edges 数组 → 这条边的 FlowEdge
       *   **卸载 → 重新挂载**（同 id）。若在这里立即清掉锁定/自动流动，
       *   用户刚点完线（刚建立的锁定）就被清掉了 → 「点击后没反应」。
       *   ✅ 与 flowManual 同样的处理：**延迟到下一帧再清**，
       *      并且只有「下一帧这条边仍不存在」才真清（= 真的被删了）。
       *      下一帧还在 → 说明是重挂载 → 把锁定/自动流动**恢复**回去。 */
      const wasLocked = edgeLocked.has(id)
      const wasAuto = flowAuto.has(id)
      edgePaths.delete(id)
      hoverDist.delete(id)
      lenCache.delete(id)
      edgeLocked.delete(id)
      scissorVisible.delete(id)
      flowAuto.delete(id)
      syncFlow(id)
      // ⚠️ 显式来源要**延迟**清：React Flow 重挂载（同 id 卸载→挂载）不是真删除，
      //    只有下一帧仍不存在这条边才清，避免「点选一下粒子就没了」。
      window.setTimeout(() => {
        if (!edgePaths.has(id)) {
          // 真的被删了 → 彻底清理
          flowManual.delete(id); syncFlow(id)
        } else {
          // 重挂载 → 把交互态恢复回去（锁定 / 自动流动）
          if (wasLocked) edgeLocked.add(id)
          if (wasAuto) flowAuto.add(id)
          syncFlow(id)
          notifyInteract()
          // ⚠️ 自动流动的恢复只是**兜底**：hover 距离在重挂载时丢了，
          //    用真实鼠标位置重算一遍最准（鼠标若已移开，就该停）。
          revalidateEdges()
        }
      }, 0)
    }
  }, [id])

  /* 剪刀按钮位置：**固定落点**，不再跟随鼠标。
     ⚠️ 原来用 rAF 每帧把 left/top 写成 `光标 - 15px`：
        按钮中心正好压在光标下 → 用户停在线上 1 秒后点「线」，
        实际点中的是剪刀 → **连线被剪断**（实测连点 4 次剪掉 4 条边）。
     现在落点在「浮出那一刻」定格在光标右下（见 updateScissorFor），
     光标位置命中的永远是线本身；要剪就自己把鼠标移过去点。 */
  const scissorStyle = showScissor
    ? { left: scissorAnchor.x, top: scissorAnchor.y }
    : undefined

  const cut = useCallback(() => {
    clearScissor()
    purgeEdgeState(id)
    requestCutEdge(id)
  }, [id])

  /* 剪刀按钮：portal 成普通 HTML 固定定位。
     ⚠️⚠️ **不要用 `<foreignObject>`**：它的 x/y 是 SVG 流内坐标，而边嵌在多层
        带 translate 的 <g> 里，单用 path 的 CTM 反算会漏掉祖先的 translate，
        实测算出 x = -5.32 → 按钮被裁到容器外，用户完全看不到。 */
  const scissorHtml = showScissor ? createPortal(
    <button
      type="button"
      title="断开这条连线"
      className="edge-scissor nodrag nopan"
      style={scissorStyle}
      onClick={(e) => { e.stopPropagation(); cut() }}
      onMouseDown={(e) => e.stopPropagation()}
    >
      <Scissors size={14} />
    </button>,
    document.body,
  ) : null

  return (
    <>
      <path
        ref={setPath}
        d={flowPath}
        fill="none"
        stroke="transparent"
        strokeWidth={20}
        style={{ pointerEvents: 'none' }}
      />
      <BaseEdge
        id={id}
        path={flowPath}
        markerEnd={markerEnd}
        style={{
          ...style,
          strokeWidth: FLOW_CONFIG.strokeWidth,
          /* ⚠️ 不要再用 `selected` 变蓝（用户实测「点击后整条线变蓝」）。
             始终保持淡白，锁定只给一圈白色微光提示。 */
          stroke: FLOW_CONFIG.lineColor,
          ...(locked ? { filter: 'drop-shadow(0 0 3px rgba(255,255,255,.55))' } : null),
        }}
      />
      {/* ── 流光：**与拖拽牵线完全同一套**（同一个 <FlowParticles>）──────────
           ⚠️⚠️ 用户 2026-10-21：「流动效果跟牵线效果不一致」。
             之前这里是另一套动效 —— 18/26 虚线打底 + 单个 46px 渐变彗星 +
             8px 光晕，周期 1.25s/2.1s；而拖拽时是 3 颗 3px 实心蓝粒子、3.2s。
             同一条线：拉着是一种样子，松手变成另一种样子，速度也不一样。
           ✅ 现在粒子部分两边共用 <FlowParticles>（dasharray / 长度 / 速度全同），
              这里只额外**留一层很淡的光晕**垫底，让静止的线也有一点"活着"的氛围。
              光晕是对静态观感的补充，不参与"流动"，所以不算破坏一致性。 */}
      {playing && (
        <g className="cv-comet">
          {/* 光晕：垫在最底，宽而淡（blur 让边缘化开，不出现"发亮的管子"） */}
          <path
            d={flowPath}
            stroke={FLOW_CONFIG.color}
            strokeWidth={8}
            strokeOpacity={0.16}
            fill="none"
            strokeLinecap="round"
            style={{ pointerEvents: 'none', filter: 'blur(3px)' }}
          />
        </g>
      )}
      {playing && <FlowParticles d={flowPath} len={pathLen} />}
      {showScissor && scissorHtml}
    </>
  )
}

export const FlowEdge = memo(FlowEdgeInner)

/** 供 Editor 注册到 React Flow 的 edgeTypes */
export const flowEdgeTypes = { flow: FlowEdge }