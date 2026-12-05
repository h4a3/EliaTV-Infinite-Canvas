// 配置检查 —— 对齐 BeefTV 设置页里的「问题诊断」入口，但做得更"能指导下一步"：
// 不只报错，还告诉用户该去哪个板块点哪个按钮。
//
// 检查项由后端 `/api/health/selfcheck` 给出（见 backend/selfcheck.py）：
// 数据库 / 豆包渠道 / 每种节点类型有没有可用模型 / 外接模型配置 / 本地服务探活 /
// Skill 文件 / 默认模型是否还指向已删的模型 / 前端产物。
import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, Loader2, RefreshCw, XCircle } from 'lucide-react'
import { api } from '../api'

interface Item {
  id: string
  label: string
  status: 'ok' | 'warn' | 'fail'
  detail: string
  hint?: string
}

const ICON = {
  ok: CheckCircle2,
  warn: AlertTriangle,
  fail: XCircle,
} as const

const TONE = {
  ok: 'text-[var(--c-ok)]',
  warn: 'text-[var(--c-warn)]',
  fail: 'text-[var(--c-danger)]',
} as const

const BG = {
  ok: 'bg-[var(--c-ok-bg)]',
  warn: 'bg-[var(--c-warn-bg)]',
  fail: 'bg-[var(--c-danger-bg)]',
} as const

export default function SelfCheck() {
  const [items, setItems] = useState<Item[] | null>(null)
  const [summary, setSummary] = useState<{ ok: number; warn: number; fail: number } | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  const run = async () => {
    setBusy(true); setErr('')
    try {
      const r: any = await api.get('/api/health/selfcheck')
      setItems(r.items || [])
      setSummary(r.summary || null)
    } catch (e) {
      setErr(`检查失败：${(e as Error).message || e}`)
    }
    setBusy(false)
  }

  useEffect(() => { void run() }, [])

  const badge = summary && (
    <span className="flex items-center gap-2 text-[11px]">
      {summary.fail > 0 && <span className="text-[var(--c-danger)]">{summary.fail} 项异常</span>}
      {summary.warn > 0 && <span className="text-[var(--c-warn)]">{summary.warn} 项提醒</span>}
      {summary.fail === 0 && summary.warn === 0 && (
        <span className="text-[var(--c-ok)]">全部通过</span>
      )}
    </span>
  )

  return (
    <section className="space-y-3">
      <div className="flex items-center gap-2">
        <div className="min-w-0 flex-1">
          <div className="text-[13px] font-medium text-[var(--c-fg)]">配置检查</div>
          <div className="mt-0.5 text-[11px] text-[var(--c-fg-5)]">
            首次使用建议点一次：检查各类节点有没有可用模型、本地服务是否连通、有没有会踩的坑。
          </div>
        </div>
        {badge}
        <button className="btn !px-2 !py-1" title="重新检查" onClick={run} disabled={busy}>
          {busy ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />}
        </button>
      </div>

      {err && (
        <div className="rounded-lg bg-[var(--c-danger-bg)] px-3 py-2 text-[11.5px] text-[var(--c-danger)]">
          {err}
        </div>
      )}

      {busy && !items && (
        <div className="flex items-center gap-2 rounded-lg border border-[var(--c-border)] px-3 py-3 text-[11.5px] text-[var(--c-fg-4)]">
          <Loader2 size={13} className="animate-spin" /> 正在检查（本地服务探活约 2 秒）…
        </div>
      )}

      {items && (
        <div className="overflow-hidden rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)]">
          {items.map((it, i) => {
            const Icon = ICON[it.status] || CheckCircle2
            return (
              <div key={it.id}
                   className={`flex items-start gap-2.5 px-4 py-2.5 ${i ? 'border-t border-[var(--c-border)]' : ''}`}>
                <Icon size={14} className={`mt-0.5 shrink-0 ${TONE[it.status]}`} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2">
                    <span className="text-[12.5px] text-[var(--c-fg)]">{it.label}</span>
                    <span className={`rounded px-1.5 py-px text-[10px] ${BG[it.status]} ${TONE[it.status]}`}>
                      {it.status === 'ok' ? '正常' : it.status === 'warn' ? '注意' : '不可用'}
                    </span>
                  </div>
                  <div className="mt-0.5 text-[11px] leading-5 text-[var(--c-fg-4)]">{it.detail}</div>
                  {it.hint && it.status !== 'ok' && (
                    <div className="mt-1 text-[11px] leading-5 text-[var(--c-accent-text)]">
                      建议：{it.hint}
                    </div>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}

      <p className="text-[10.5px] leading-5 text-[var(--c-fg-5)]">
        检查不会消耗生成额度：外接模型只校验配置完整性，只有跑在本机的服务（Ollama / LM Studio）
        才会真发一次请求探活。
      </p>
    </section>
  )
}
