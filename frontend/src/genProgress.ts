/**
 * 生成进度中心（用户 2026-10-18：AI 对话栏点「开启」后要能拿到生成进度最新信息）。
 *
 * 解决的问题
 * ──────────
 *  1. AI 对话栏（Sidebar）里那条「开启浏览器通知，及时获取最新消息」**一直是纯装饰**：
 *     按钮没绑任何事件、✕ 也不生效。而画布上的图片/视频节点正在后台跑生成任务，
 *     对话栏对此**一无所知** —— 面板开着也只能干等。
 *  2. 生成进度的真值（genBusy / pct）都**封在各个节点组件的局部 state 里**，
 *     对话栏拿不到；而这些 state 又会因为 React Flow 重挂载而复位（同一个老毛病）。
 *
 * 做法
 * ────
 *  把「谁在生成、到几成了、成没成」收敛成**模块级唯一真值**，
 *  节点在关键节点上报，Sidebar 订阅。面板侧只读，不反向控制。
 *
 * ⚠️ 三条设计铁律（与 FlowEdge 同源，都是踩过坑的）：
 *  ① 模块级 Map 改动**不会**触发 React 重渲染 → 必须有 `subs` 主动通知。
 *  ② 节点会被重挂载（点选/拖动/切 tab），所以真值不能放节点组件的 state；
 *     同一批任务用 `key` 去重，重挂载后重复上报不会产生第二条记录。
 *  ③ 任务完成/失败后**保留**记录一段时间再清理，否则对话栏一收到就消失，
 *     用户根本没时间看。
 */
import { useEffect, useState } from 'react'

/** 一个生成任务的实时状态 */
export interface GenTask {
  /** 稳定标识：`节点id::本次生成序号`。重挂载后重复上报能命中同一条。 */
  key: string
  nodeId: string
  kind: 'image' | 'video' | 'text' | 'audio' | 'other'
  title: string
  status: 'running' | 'done' | 'error'
  /** 0~100。⚠️ 豆包等接口**不返回真实进度**，由节点侧按耗时估算、
   *  封顶 96，完成时置 100（与节点卡片上的显示同源）。 */
  pct: number
  startedAt: number
  endedAt?: number
  error?: string
  fileId?: string
}

/* ══ 状态 ══════════════════════════════════════════════════════════════ */

/** 任务表：key → 任务。**刻意不按节点 id 存**，这样同一节点连续生成两次
 *  会成为两条独立记录（用户能看到「上一张 / 这一张」都完成过）。 */
const tasks = new Map<string, GenTask>()

/** 订阅者。⚠️ 模块级 Set 不会触发重渲染，改完必须 notify。 */
const subs = new Set<() => void>()

/** 序号：同一节点第几次生成。拼进 key，让多次生成互不覆盖。 */
const seqByNode = new Map<string, number>()

/** 已弹过系统通知的任务（节点重挂载会重复上报，不去重用户会收到一串重复通知） */
const notifiedKeys = new Set<string>()

/** 已完成 / 已失败的清理定时器 */
const cleanupTimers = new Map<string, number>()

/** 成功的保留 5 分钟、失败保留 60 秒。设 0 的话消息一出现就没了，用户来不及看。 */
const KEEP_DONE_MS = 5 * 60 * 1000
const KEEP_ERROR_MS = 60 * 1000

/**
 * 唯一的变更通知出口。
 * ⚠️ 系统通知也挂在这里：任何一次状态变化后扫一遍「刚结束且还没通知过」的任务，
 *    有就弹一条。这样不依赖谁来调 —— 节点只管上报，推送是这里的副作用。
 */
function notify() {
  subs.forEach((fn) => fn())
  flushNotifications()
}

function flushNotifications() {
  for (const t of tasks.values()) {
    if (t.status === 'running') continue
    if (notifiedKeys.has(t.key)) continue
    notifiedKeys.add(t.key)
    autoNotify(t)
  }
}

/* ══ 供节点侧调用 ══════════════════════════════════════════════════════ */

export interface StartOpts {
  nodeId: string
  kind: GenTask['kind']
  title?: string
}

/** 开始一个生成任务，返回 key（结束时用它收尾）。 */
export function genStart(o: StartOpts): string {
  const n = (seqByNode.get(o.nodeId) ?? 0) + 1
  seqByNode.set(o.nodeId, n)
  const key = `${o.nodeId}::${n}`
  tasks.set(key, {
    key,
    nodeId: o.nodeId,
    kind: o.kind,
    title: o.title || `生成任务 ${n}`,
    status: 'running',
    pct: 0,
    startedAt: Date.now(),
  })
  notify()
  return key
}

/** 更新进度（0~100）。节流：变化 ≥5% 或距上次 ≥1.2s 才通知，
 *  避免节点侧 400ms 一次的 tick 把对话栏刷爆。 */
const lastPushAt = new Map<string, { pct: number; at: number }>()
export function genProgress(key: string, pct: number) {
  const t = tasks.get(key)
  if (!t || t.status !== 'running') return
  const p = Math.max(0, Math.min(100, Math.round(pct)))
  if (p === t.pct) return
  t.pct = p
  const last = lastPushAt.get(key)
  const now = Date.now()
  // 前段进度变化快，可以勤报；后段降频
  const minGap = p < 10 ? 0 : 1200
  if (!last || p - last.pct >= 5 || now - last.at >= minGap) {
    lastPushAt.set(key, { pct: p, at: now })
    notify()
  }
}

/** 生成成功 */
export function genDone(key: string, opts: { fileId?: string; title?: string } = {}) {
  const t = tasks.get(key)
  if (!t) return
  t.status = 'done'
  t.pct = 100
  t.endedAt = Date.now()
  if (opts.fileId) t.fileId = opts.fileId
  if (opts.title) t.title = opts.title
  lastPushAt.delete(key)
  notify()
  scheduleCleanup(key)
}

/** 生成失败 */
export function genError(key: string, error: string) {
  const t = tasks.get(key)
  if (!t) return
  t.status = 'error'
  t.endedAt = Date.now()
  t.error = error
  lastPushAt.delete(key)
  notify()
  scheduleCleanup(key)
}

function scheduleCleanup(key: string) {
  const prev = cleanupTimers.get(key)
  if (prev) window.clearTimeout(prev)
  const t = tasks.get(key)
  if (!t) return
  const ttl = t.status === 'error' ? KEEP_ERROR_MS : KEEP_DONE_MS
  cleanupTimers.set(key, window.setTimeout(() => {
    cleanupTimers.delete(key)
    const cur = tasks.get(key)
    // 又变回 running（节点重挂载后又点了一次）就不清
    if (cur && cur.status === 'running') return
    tasks.delete(key)
    lastPushAt.delete(key)
    notify()
  }, ttl))
}

/** 节点被删 → 它名下所有任务一并清掉（否则对话栏会一直挂着幽灵任务）。 */
export function genDropNode(nodeId: string) {
  let changed = false
  for (const [k, t] of tasks) {
    if (t.nodeId === nodeId) { tasks.delete(k); changed = true }
  }
  if (seqByNode.get(nodeId) === 1) seqByNode.delete(nodeId)
  if (changed) notify()
}

/** 画布切换 → 清空（不同画布的任务不该混在一起）。 */
export function genReset() {
  if (!tasks.size && !notifiedKeys.size) return
  cleanupTimers.forEach((t) => window.clearTimeout(t))
  cleanupTimers.clear()
  tasks.clear()
  lastPushAt.clear()
  seqByNode.clear()
  notifiedKeys.clear()
  notify()
}

/* ══ 供 Sidebar 订阅 ═══════════════════════════════════════════════════ */

function snapshot(): GenTask[] {
  return [...tasks.values()].sort((a, b) => b.startedAt - a.startedAt)
}

/** 订阅任务列表（新的在前）。 */
export function useGenTasks(): GenTask[] {
  const [list, setList] = useState<GenTask[]>(snapshot)
  useEffect(() => {
    const sync = () => setList(snapshot())
    subs.add(sync)
    // 挂载时同步一次：真值在模块级，可能订阅之前就有任务了
    sync()
    return () => { subs.delete(sync) }
  }, [])
  return list
}

/* ══ 浏览器通知 ════════════════════════════════════════════════════════ */

export type NotifyState = NotificationPermission | 'unsupported'

export function currentPermission(): NotifyState {
  if (typeof window === 'undefined' || !('Notification' in window)) return 'unsupported'
  return Notification.permission
}

/** 是否已经开启（并记住用户的选择，刷新后不再反复提示）。 */
export function notifyEnabled(): boolean {
  return typeof window !== 'undefined' && 'Notification' in window
    && Notification.permission === 'granted'
}

/** 那条提示条要不要显示：还没开通过 → 显示；用户点过 ✕ → 永久不再显示。 */
export function shouldShowNotifyBar(): boolean {
  if (typeof window === 'undefined') return false
  if (localStorage.getItem('genNotifyBar') === 'off') return false
  // 已经授权过就不用再提示了
  if (notifyEnabled()) return false
  return true
}
export function dismissNotifyBar() { localStorage.setItem('genNotifyBar', 'off') }

/**
 * 请求开启浏览器通知。
 *
 * ⚠️⚠️ **`Notification.requestPermission()` 必须由用户手势直接调用**：
 *   前面只要隔着 await / setTimeout，Chrome 就判定「非用户发起」直接拒绝，
 *   而且不报错（表现为「点了开启但没反应」）。
 *   所以这个函数虽是 async，**第一行就同步调用** requestPermission，中间不插任何 await。
 */
export async function requestNotifyPermission(): Promise<NotifyState> {
  if (typeof window === 'undefined' || !('Notification' in window)) return 'unsupported'
  let p: NotificationPermission = Notification.permission
  try {
    p = await Notification.requestPermission()
  } catch {
    p = Notification.permission
  }
  if (p === 'granted') {
    // 立刻弹一条确认：用户点了「开启」后如果什么都没发生，会以为没点上
    try {
      const n = new Notification('通知已开启', {
        body: '生成任务完成时会第一时间提醒你',
        tag: 'gen-notify-on',
        silent: true,
      })
      n.onclick = () => { window.focus(); n.close() }
    } catch { /* 忽略：某些环境弹不出来 */ }
  }
  notify()
  return p
}

/** 发一条系统通知（仅在已授权时）。 */
function pushNotify(title: string, body: string, tag: string) {
  if (!notifyEnabled()) return
  try {
    const n = new Notification(title, { body, tag })
    n.onclick = () => { window.focus(); n.close() }
  } catch { /* 某些环境（如非安全上下文的 iframe）会抛 */ }
}

const KIND_LABEL: Record<GenTask['kind'], string> = {
  image: '图片', video: '视频', text: '文本', audio: '音频', other: '内容',
}
export function kindLabel(k: GenTask['kind']) { return KIND_LABEL[k] || '内容' }

function autoNotify(t: GenTask) {
  if (!notifyEnabled()) return
  if (t.status === 'done') {
    pushNotify(`${kindLabel(t.kind)}生成完成`, t.title, `gen-${t.key}`)
  } else if (t.status === 'error') {
    pushNotify(`${kindLabel(t.kind)}生成失败`, t.error || t.title, `gen-${t.key}`)
  }
}

/* ══ 展示辅助 ══════════════════════════════════════════════════════════ */

/** 已耗时（秒），向上取整。running 时按 now-起点，结束态按终点-起点。 */
export function elapsedSec(t: GenTask, now = Date.now()): number {
  const end = t.endedAt ?? now
  return Math.max(0, Math.round((end - t.startedAt) / 1000))
}

/* ══ 调试钩子 ══════════════════════════════════════════════════════════
   只在开发构建挂到window，供 Playwright 之类的自动化直接驱动/断言，
   生产包不会执行（import.meta.env.DEV 由 Vite 在构建时静态剔除）。
   ⚠️ 不要拿它当业务通道 —— 它没有类型保护，只是给测试开一扇门。 */
if (import.meta.env.DEV) {
  ;(window as any).__genProgress = {
    genStart, genProgress, genDone, genError, genDropNode, genReset,
    useGenTasks, pushNotify, snapshot,
  }
}