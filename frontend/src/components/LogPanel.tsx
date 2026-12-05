// 实时日志面板：统一展示 DeepSeek / 豆包 / 系统日志（SSE 实时推送）
import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, ScrollText, Trash2, X, Send, Check } from 'lucide-react'
import { api } from '../api'

interface LogEntry {
  ts: string
  source: string
  level: string
  message: string
  task_id?: string
  account_id?: string
  stream?: boolean
  stream_key?: string
}

const LEVEL_STYLE: Record<string, string> = {
  info: 'text-[var(--c-fg-3)]',
  ok: 'text-[var(--c-ok)]',
  step: 'text-[var(--c-accent)]',
  warn: 'text-[var(--c-warn)]',
  error: 'text-[var(--c-danger)]',
}

const SOURCE_STYLE: Record<string, string> = {
  DeepSeek: 'bg-[var(--c-info-bg)] text-[var(--c-accent-text)]',
  豆包: 'bg-[var(--c-info-bg)] text-[var(--c-accent-text)]',
  系统: 'bg-[var(--c-fill)] text-[var(--c-fg-2)]',
  视频日志: 'bg-[var(--c-ok-bg,var(--c-info-bg))] text-[var(--c-ok)]',
}

/* 分类 tab（用户 2026-10-21：日志里加一个「视频日志」分类）。
   ⚠️ 不加 DeepSeek —— 用户明确「DeepSeek 不需要」。 */
const TABS = ['全部', '视频日志', '豆包', '系统'] as const
type Tab = typeof TABS[number]

/**
 * 把豆包那份「视频生成参数确认」清单解析成表格行。
 *
 * 原文形如（Markdown 列表）：
 *     **视频生成参数确认**
 *     - **模型：** Seedance 2.0 Fast
 *     - **时长：** 5 秒
 *     - **画面内容：** 古风青衣女子立于江南石桥……
 * 用户 2026-10-21：「参数可以用表格的形式显示在日志里」——散在正文里看不清，
 * 表格一眼就能核对每一项。
 *
 * 兼容三种写法：`- **键：** 值` / `- 键：值` / `1. 键：值`。
 */
function parseConfirmRows(text: string): { label: string; value: string }[] {
  const rows: { label: string; value: string }[] = []
  for (const raw of (text || '').split('\n')) {
    const line = raw.trim()
    if (!line) continue
    // 去掉列表符号 ** 和 #
    const m = line
      .replace(/^[-*•]\s*/, '')
      .replace(/^\d+[.、]\s*/, '')
      .match(/^\*{0,2}([^：:]{1,16})\*{0,2}\s*[：:]\s*\*{0,2}(.*)$/)
    if (!m) continue
    const label = m[1].replace(/\*/g, '').trim()
    const value = m[2].replace(/\*/g, '').trim()
    if (!label || !value) continue
    // 排除标题行本身
    if (/参数确认|以下参数/.test(label)) continue
    rows.push({ label, value })
  }
  return rows
}

export default function LogPanel({ onClose }: { onClose: () => void }) {
  const [logs, setLogs] = useState<LogEntry[]>([])
  const bottomRef = useRef<HTMLDivElement>(null)
  const [tab, setTab] = useState<Tab>('全部')
  /** 正在提交参数的任务 id（每个任务一个） */
  const [sending, setSending] = useState<Record<string, boolean>>({})
  /* ⚠️ 2026-10-21 二次调整（用户）：「一条任务一条核对参数信息，
     把修改提示词对话框删掉，改成取消生成」——
     确认清单只作**展示**，不再让用户在日志里改内容。
     ⚠️ 第三次（用户实测反馈）：「只有取消生成按钮，没有生成按钮」——
     自动确认关掉之后，**必须**留一个「生成」按钮把确认发出去，否则任务永远不动。
     → 卡片下方并排两个按钮：生成（确认并开始） / 取消生成。 */
  const [cancelled, setCancelled] = useState<Record<string, boolean>>({})
  const [started, setStarted] = useState<Record<string, boolean>>({})
  /* ⚠️⚠️ 用户实测：「取消过后刷新/重新打开，卡片上又出现生成+取消生成按钮」。
     原因：`cancelled` 只是组件内的临时状态，刷新就没了。
     ✅ 现在从**任务表**读真实状态（provider_task_id → status），
        刷新多少次都以服务端为准；豆包/系统等通用日志不受影响。 */
  const [statusMap, setStatusMap] = useState<Record<string, string>>({})
  /* 「打开豆包网页端」的状态（用户 2026-10-24：日志面板里只有「取消生成」，
     没有能回复「确认」的入口 → 用户没法让任务开始）。
     ⚠️ 只能**打开网页让用户自己回复**，绝不能自动代填「确认」——
        会被豆包判人机验证、账号风控（已踩过）。 */
  const [openingConfirm, setOpeningConfirm] = useState<Record<string, boolean>>({})
  const [confirmMsg, setConfirmMsg] = useState<Record<string, string>>({})

  useEffect(() => {
    const cid = (window.location.hash.match(/#\/c\/([a-z0-9]+)/) || [])[1] || ''
    if (!cid) return
    let stop = false
    const load = async () => {
      try {
        const r: any = await api.get(`/api/tasks?canvas_id=${cid}`)
        const m: Record<string, string> = {}
        for (const t of (r?.tasks || [])) {
          if (t?.provider_task_id) m[String(t.provider_task_id)] = String(t.status || '')
        }
        if (!stop) setStatusMap(m)
      } catch { /* ignore */ }
    }
    void load()
    const timer = window.setInterval(load, 4000)
    return () => { stop = true; window.clearInterval(timer) }
  }, [])

  const shown = tab === '全部' ? logs : logs.filter((l) => l.source === tab)

  /** 「生成」：把确认语发回豆包，正式开始生成（自动核对关掉时靠它） */
  const startTask = async (taskId: string) => {
    if (!taskId || sending[taskId]) return
    setSending((p) => ({ ...p, [taskId]: true }))
    try {
      const r: any = await api.post(`/api/hub/tasks/${taskId}/confirm_params`, {})
      if (r?.ok) {
        setStarted((p) => ({ ...p, [taskId]: true }))
        setStatusMap((m) => ({ ...m, [taskId]: 'running' }))
      }
      else window.dispatchEvent(new CustomEvent('flash-toast', {
        detail: { message: String(r?.error || '生成失败') },
      }))
    } catch (e) {
      window.dispatchEvent(new CustomEvent('flash-toast', {
        detail: { message: String((e as Error).message || '生成失败') },
      }))
    } finally {
      setSending((p) => ({ ...p, [taskId]: false }))
    }
  }

  /** 「确定生成」：把**确认语直接发给豆包**，任务正式开始生成。
   *  ⚠️ 用户 2026-10-24：「不需要打开豆包网页端并确认，
   *     只需要我们在画布里面自己点击按钮就可以发送信息了」。
   *  ⚠️ 后端 `confirm_params` 只在**用户主动点**时才代发消息（后台自动发会被判人机验证）。 */
  const openConfirm = async (taskId: string) => {
    if (!taskId || openingConfirm[taskId]) return
    setOpeningConfirm((p) => ({ ...p, [taskId]: true }))
    setConfirmMsg((p) => ({ ...p, [taskId]: '' }))
    try {
      const r: any = await api.post(`/api/hub/tasks/${taskId}/confirm_params`, {})
      if (r?.ok) {
        /* 不再本地弹「已发送确认…」：后端已经把它写进视频日志，
           这条会从 /api/logs/events 流回来 —— 同一条信息只出现一次。 */
        setConfirmMsg((p) => ({ ...p, [taskId]: '' }))
        setStarted((p) => ({ ...p, [taskId]: true }))
      } else {
        setConfirmMsg((p) => ({ ...p, [taskId]: String(r?.error || '发送确认失败，请重试') }))
      }
    } catch (e) {
      setConfirmMsg((p) => ({ ...p, [taskId]: `发送确认失败：${(e as Error).message || e}` }))
    } finally { setOpeningConfirm((p) => ({ ...p, [taskId]: false })) }
  }

  /** 「取消生成」：停掉 hub 轮询 + 把本地任务标记 cancelled → 视频节点回到编辑态 */
  const cancelTask = async (taskId: string) => {
    if (!taskId || sending[taskId]) return
    setSending((p) => ({ ...p, [taskId]: true }))
    try {
      /* ⚠️⚠️ 走**工作台**的取消接口，不是 hub 的（用户 2026-10-23）：
         只取消 hub → 本地 tasks 行仍是 running → 视频节点的轮询（1.5s）
         立刻把「生成中」浮层挂回去，看起来像「取消了但还在生成」。
         这个接口一次处理两边（本地置 cancelled + 通知 hub 停轮询）。 */
      const r: any = await api.post(`/api/tasks/${taskId}/cancel`, {})
      if (r?.ok) {
        /* ⚠️ 任务其实已经结束了（接口返回 already + 真实状态）时，
           不能谎报「已取消，节点已回到编辑态」—— 那会让用户以为是他取消的。
           直接把真实状态写回去，并提示一句。 */
        if (r.already && r.status && r.status !== 'cancelled') {
          setStatusMap((m) => ({ ...m, [taskId]: String(r.status) }))
          window.dispatchEvent(new CustomEvent('flash-toast', {
            detail: { message: r.status === 'done' ? '这个任务已经生成完成了，无需取消' : '这个任务已经结束了，无需取消' },
          }))
          return
        }
        setCancelled((p) => ({ ...p, [taskId]: true }))
        setStatusMap((m) => ({ ...m, [taskId]: 'cancelled' }))
        /* ⚠️ 立刻通知画布上的视频节点退出「生成中」。
           光靠节点每 1.5s 轮询本地任务，遇到标签页在后台被节流时会拖很久
           （用户实测：点了取消，节点还显示「生成中 70s」）。 */
        window.dispatchEvent(new CustomEvent('video:task-cancelled',
          { detail: { hubTaskId: taskId } }))
      }
      else window.dispatchEvent(new CustomEvent('flash-toast', {
        detail: { message: String(r?.error || '取消失败') },
      }))
    } catch (e) {
      window.dispatchEvent(new CustomEvent('flash-toast', {
        detail: { message: String((e as Error).message || '取消失败') },
      }))
    } finally {
      setSending((p) => ({ ...p, [taskId]: false }))
    }
  }

  useEffect(() => {
    /* ⚠️ 2026-10-21 用户：「一个画布一个视频日志，刷新/重启后都不丢」。
       带上 canvas_id 之后：
         · 服务端只推**这个画布**的「豆包/视频日志」（系统与访问日志仍全局）；
         · 连接建立时服务端会先把**落库的历史**补发一遍 ——
           所以刷新页面、甚至重启后端，之前的生成日志都还在。 */
    const cid = (window.location.hash.match(/#\/c\/([a-z0-9]+)/) || [])[1] || ''
    const es = new EventSource(`/api/logs/events${cid ? `?canvas_id=${cid}` : ''}`)
    es.onmessage = (e) => {
      try {
        const entry = JSON.parse(e.data) as LogEntry
        if (entry.stream && entry.stream_key) {
          setLogs((prev) => {
            // 同一条流式日志合并到已有行，而不是每片段新增一行
            const reversed = [...prev].reverse()
            const idx = reversed.findIndex((l) => l.stream_key === entry.stream_key)
            if (idx >= 0) {
              const i = prev.length - 1 - idx
              const copy = [...prev]
              copy[i] = { ...copy[i], ts: entry.ts, message: copy[i].message + entry.message }
              return copy
            }
            return [...prev.slice(-499), entry]
          })
        } else {
          setLogs((prev) => [...prev.slice(-499), entry])
        }
      } catch { /* ignore malformed */ }
    }
    // EventSource 断线会自动重连，无需手动处理
    return () => es.close()
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [logs])

  return (
    <aside className="flex w-[340px] shrink-0 flex-col border-r border-[var(--c-border)] bg-[var(--c-app)]">
      {/* 头部 */}
      <div className="flex items-center gap-2 border-b border-[var(--c-border)] px-3.5 py-3">
        <ScrollText size={15} className="text-[var(--c-ok)]" />
        <span className="text-[13px] font-medium">实时日志</span>
        <span className="ml-auto flex items-center gap-1">
          <button className="node-toolbar-btn" title="清空日志" onClick={() => setLogs([])}>
            <Trash2 size={14} />
          </button>
          <button className="node-toolbar-btn" title="关闭日志" onClick={onClose}>
            <X size={14} />
          </button>
        </span>
      </div>

      {/* 分类 tab（用户 2026-10-21：加「视频日志」分类；DeepSeek 不要） */}
      <div className="flex items-center gap-1 border-b border-[var(--c-border)] px-2.5 py-1.5">
        {TABS.map((t) => (
          <button key={t} onClick={() => setTab(t)}
                  className={`rounded-md px-2 py-0.5 text-[11.5px] transition ${
                    tab === t
                      ? 'bg-[var(--c-accent)] text-[var(--c-on-accent)]'
                      : 'text-[var(--c-fg-3)] hover:bg-[var(--c-hover)] hover:text-[var(--c-fg)]'
                  }`}>
            {t}
          </button>
        ))}
        <span className="ml-auto text-[10.5px] text-[var(--c-fg-5)]">{shown.length} 条</span>
      </div>

      {/* 日志区 */}
      {/* ⚠️ 2026-10-21 用户：「日志的字体改成和其他内容一样」。
          之前这里挂了 `font-mono`（等宽字体），整块看起来像终端 dump，
          和面板标题、分类 tab、按钮的中文字体不是一套，视觉上很割裂。
          ✅ 改为继承全局字体（index.css 的 PingFang SC / 微软雅黑 / Segoe UI）。
          ⚠️ 时间列保留 `tabular-nums` —— 不是等宽字体，但数字宽度一致，
             时间戳仍然对齐，不会因为换字体变参差。 */}
      <div className="min-h-0 flex-1 space-y-0.5 overflow-y-auto px-3 py-3 text-[11.5px] leading-relaxed">
        {shown.length === 0 && (
          <div className="pt-16 text-center text-[12px] leading-6 text-[var(--c-fg-5)]">
            暂无日志<br />豆包输出会实时显示在这里
          </div>
        )}
        {shown.map((log, i) => {
          /* 「视频日志」条目 = 豆包发来的**参数确认清单** →
             ① 用**表格**渲染（用户 2026-10-21：「参数可以用表格的形式显示」）
             ② 下方给一个**可编辑输入框** + 「核对参数并提交」按钮
                （用户：「最好弄个输入框，如果有问题可以简单输入备注」）
             ⚠️ 只给**带 task_id** 的视频日志加输入框和按钮（没有 id 没法提交）。 */
          const isVideoLog = log.source === '视频日志'
          const rows = isVideoLog ? parseConfirmRows(log.message) : []
          /* 表格上方那句人话（「我将为你生成一条…请先确认以下参数」） */
          const intro = isVideoLog
            ? (log.message
                .split('\n')
                .map((l) => l.trim())
                .find((l) => l && !/^[-*•\d]/.test(l) && !/参数确认/.test(l)) || '')
            : ''
          const tid = log.task_id || ''
          /* 以**服务端任务状态**为准（刷新后按钮不会重新冒出来）：
               cancelled/failed → 只显示「已取消」
               done            → 只显示「已完成」
               running/queued  → 只给「取消生成」
               其它            → 「生成」+「取消生成」 */
          const st = statusMap[tid] || ''
          const isCancelled = isVideoLog && (cancelled[tid] || st === 'cancelled' || st === 'failed')
          const isDone = isVideoLog && st === 'done'
          const isRunning = st === 'running' || st === 'queued'
          const showStart = isVideoLog && !!tid && !isCancelled && !isDone && !isRunning && !started[tid]
          const showCancel = isVideoLog && !!tid && !isCancelled && !isDone
          /* 用户要求：需要确认参数时，日志里要有一条**红色提示框**（不是普通黄字） */
          const needConfirmBox = /等你确认|需要确认参数|请先确认/.test(log.message || '')
          /* ⚠️⚠️ **「打开豆包网页端」按钮的显示条件**（用户 2026-10-24：
             「生成视频的视频日志只出现了取消生成按钮，没有确定生成按钮，
              导致我无法给豆包发送确认信息」）。
             豆包要求确认参数时，**唯一**能真正让任务开始的入口就是这个按钮 ——
             节点胶囊里有，但**日志面板里没有** → 用户在这个面板里干等。
             判据：这条日志需要用户确认（视频日志本身就是豆包给的参数确认清单，
             或消息里明说「等你确认/需要确认参数」）+ 还没取消/完成 + 有 hub 任务 id。 */
          const needConfirm = !!tid && !isCancelled && !isDone
            && (isVideoLog || needConfirmBox)
          return (
            <div key={i} className="border-b border-[var(--c-border-2)] py-1">
              <div className="flex gap-2">
                <span className="shrink-0 tabular-nums text-[var(--c-fg-5)]">{log.ts}</span>
                <span className={`shrink-0 self-start rounded px-1.5 py-0.5 text-[10px] ${SOURCE_STYLE[log.source] || SOURCE_STYLE['系统']}`}>
                  {log.source}
                </span>
                <div className={`min-w-0 flex-1 break-words ${LEVEL_STYLE[log.level] || 'text-[var(--c-fg-2)]'}`}>
                  {needConfirmBox && rows.length === 0 ? (
                    <div className="rounded-lg border border-[var(--c-danger-border,#5b2626)]
                                    bg-[var(--c-danger-bg,rgba(255,77,79,.10))]
                                    px-2.5 py-2 text-[11.5px] text-[var(--c-danger)]">
                      <div className="mb-0.5 flex items-center gap-1.5 font-medium">
                        <AlertTriangle size={12} /> 需要你确认参数
                      </div>
                      <div className="text-[var(--c-fg-2)]">{log.message}</div>
                    </div>
                  ) : rows.length > 0 ? (
                    <>
                      {intro && <div className="mb-1.5 text-[var(--c-fg-2)]">{intro}</div>}
                      <table className="w-full table-fixed border-collapse">
                        <tbody>
                          {rows.map((r, j) => (
                            <tr key={j} className="border-b border-[var(--c-border-2)] last:border-0">
                              <td className="w-[76px] py-1 pr-2 align-top text-[var(--c-fg-4)]">{r.label}</td>
                              <td className="py-1 align-top text-[var(--c-fg)]">{r.value}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </>
                  ) : (
                    <span>{log.message}</span>
                  )}
                </div>
              </div>
              {(showStart || showCancel || needConfirm) && (
                <div className="mt-1.5 ml-1 flex flex-wrap items-center gap-1.5">
                  {showStart && !needConfirm && <button
                    disabled={!!sending[tid] || !!started[tid]}
                    onClick={() => void startTask(tid)}
                    /* 与画布胶囊里的「确定生成」保持一致：灰白底、主题前景色
                       （用户 2026-10-24：不要强调蓝，要跟整体外观匹配） */
                    className="nodrag nowheel inline-flex items-center gap-1.5 rounded-lg
                               border border-[var(--c-border)] bg-[var(--c-chip-on)] px-2 py-1
                               text-[11px] text-[var(--c-fg)] transition
                               hover:bg-[var(--c-hover)] disabled:opacity-50">
                    {sending[tid] ? '处理中…' : <><Send size={11} /> 生成</>}
                  </button>}
                  {needConfirm && <button
                    disabled={!!openingConfirm[tid]}
                    onClick={() => void openConfirm(tid)}
                    title="把确认发给豆包，任务正式开始生成"
                    className="nodrag nowheel inline-flex items-center gap-1.5 rounded-lg
                               border border-[var(--c-accent)] bg-[var(--c-accent)] px-2 py-1
                               text-[11px] text-[var(--c-on-accent)] transition
                               hover:opacity-90 disabled:opacity-50">
                    {openingConfirm[tid] ? '发送中…' : <><Check size={11} /> 确定生成</>}
                  </button>}
                  {showCancel && <button
                    disabled={!!sending[tid]}
                    onClick={() => void cancelTask(tid)}
                    className="nodrag nowheel inline-flex items-center gap-1.5 rounded-lg
                               border border-[var(--c-danger-border,#5b2626)] px-2 py-1 text-[11px]
                               text-[var(--c-danger)] transition hover:bg-[var(--c-hover)] disabled:opacity-50">
                    <X size={11} /> 取消生成
                  </button>}
                </div>
              )}
              {needConfirm && confirmMsg[tid] && (
                <div className="mt-1 ml-1 text-[11px] text-[var(--c-fg-3)]">
                  {confirmMsg[tid]}
                </div>
              )}
              {isCancelled && (
                <div className="mt-1.5 ml-1 inline-flex items-center gap-1.5 text-[11px] text-[var(--c-fg-4)]">
                  <X size={11} /> 已取消，视频节点已回到编辑状态
                </div>
              )}
              {isDone && (
                <div className="mt-1.5 ml-1 inline-flex items-center gap-1.5 text-[11px] text-[var(--c-ok)]">
                  <Check size={11} /> 已生成完成
                </div>
              )}
              {started[tid] && !isCancelled && !isDone && (
                <div className="mt-1.5 ml-1 inline-flex items-center gap-1.5 text-[11px] text-[var(--c-ok)]">
                  <Check size={11} /> 已提交，豆包开始生成
                </div>
              )}
            </div>
          )
        })}
        <div ref={bottomRef} />
      </div>
    </aside>
  )
}
