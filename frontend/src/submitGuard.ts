/**
 * 生成提交的「幂等键 + 提交状态」——对齐 BeefTV 的
 * `taskClientOperationId` / `generationSubmissionState` 设计。
 *
 * ⚠️⚠️ 为什么不能只用组件里的 ref（用户 2026-10-23 审计）：
 *   幂等键如果只存在 `useRef` 里，**刷新页面就丢了**。
 *   而「提交发出去了、响应没回来」这种情况恰恰最可能伴随刷新/关页 ——
 *   用户以为没提交成功、再点一次 → 后端看到的是**新的 op id** → 又扣一次费。
 *   ✅ 所以把 op id 和提交状态写进**节点 meta**（随画布保存到后端），
 *      刷新后仍在 → 重试会复用同一个 op id → 后端直接返回原任务。
 *
 * 状态语义（与 BeefTV 一致）：
 *   submitting → 正在提交
 *   accepted   → 后端已受理（有 task_id）
 *   rejected   → 明确被拒（4xx，例如参数不合法 / 409 冲突）→ 可安全重试
 *   unknown    → **结果未知**（网络失败 / 408 / 5xx）→ 不要新建任务，沿用原 op id 重试
 */

export type SubmissionState = 'submitting' | 'accepted' | 'rejected' | 'unknown'

/** 节点 meta 里用到的字段名（与后端 tasks 表无关，只是前端持久化位置） */
export const SUBMIT_META = {
  opId: 'taskClientOperationId',
  state: 'generationSubmissionState',
  stage: 'taskStage',
} as const

/** 提交结果是否「未知」——未知就不能当成失败重来。
 *
 * 判据与 BeefTV 的 `submissionAcceptanceUnknown` 一致：
 *   没有状态码（fetch 直接抛：断网/DNS/CORS）
 *   或 408（超时）
 *   或 >= 500（服务端错误，可能已经处理了）
 *   ⇒ 未知
 * 其余 4xx 都是明确的拒绝，重试安全。
 */
export function submissionAcceptanceUnknown(err: unknown): boolean {
  const status = (err as { status?: number } | null | undefined)?.status
  if (typeof status !== 'number') return true
  return status === 408 || status >= 500
}

/** 从节点 meta 里取幂等键；没有就新建一个。
 *
 * `reused=true` 说明这是**上次未确认的提交**，本次是复用它 ——
 * 后端会按 client_op_id 去重，不会产生第二个任务、也不会重复计费。
 */
export function resolveClientOperation(
  nodeId: string,
  kind: 'v' | 'i' | 'a',
  meta: Record<string, unknown> | undefined,
): { opId: string; reused: boolean } {
  const existing = meta?.[SUBMIT_META.opId]
  if (typeof existing === 'string' && existing) {
    return { opId: existing, reused: true }
  }
  return {
    opId: `${nodeId}:${kind}:${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
    reused: false,
  }
}

/**
 * 把提交状态合并进节点 meta 并发给 Editor 持久化。
 *
 * ⚠️ 必须自己 merge：`node:update` 的 patch 是**整体替换** `data.meta`，
 *    直接传 `{ [SUBMIT_META.state]: x }` 会把 meta 里别的字段（refImages、
 *    frameRole、introRatioShown…）全冲掉。
 *
 * 传 `undefined` 表示**删除该键**（用于成功后清空 op id）。
 */
export function writeSubmitMeta(
  nodeId: string,
  current: Record<string, unknown> | undefined,
  patch: Record<string, unknown>,
): Record<string, unknown> {
  const next: Record<string, unknown> = { ...(current || {}) }
  for (const [k, v] of Object.entries(patch)) {
    if (v === undefined) delete next[k]
    else next[k] = v
  }
  window.dispatchEvent(new CustomEvent('node:update', { detail: { id: nodeId, patch: { meta: next } } }))
  return next
}

/** 提交阶段的文案（写进 meta.taskStage，视频节点进度条会读它） */
export const SUBMIT_STAGE_TEXT: Record<SubmissionState, string> = {
  submitting: '正在提交生成任务',
  accepted: '',
  rejected: '',
  unknown: '提交结果未确认，请先查询原任务',
}

/** 状态未知时给用户的提示（不要让他直接点「重新生成」） */
export const UNKNOWN_HINT =
  '上次提交的结果没有确认（网络中断或服务端错误），可能已经在生成。' +
  '再点一次会复用同一个提交、不会重复扣费；也可以先等一会儿看原任务是否出现。'
