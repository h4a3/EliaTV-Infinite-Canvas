/* 账号池面板 —— 结构与视觉移植自 freewind/workbuddy2api-panel（MIT）的
   Web 管理面板（internal/panel）。原项目是独立页面 + 原生 JS 渲染表格，
   这里改写为 React 组件，并接到本项目自己的豆包 hub。

   移植对照：
     顶部统计条  ← 原 .stats（账号总数 / 可用 / 冷却中 / 已禁用 / 额度 / 已用）
     账号表格    ← 原 renderAccounts()，列结构、健康色条、积分量条原样保留
     「积分」列   ← 换成本 hub 的「今日额度」（quota_used / quota_limit）
     「成功/失败」← 换成本 hub 的「累计调用 / 连续失败」
     「在途/用量」← 本 hub 无对应数据，省略
   原项目的「粘性会话」本 hub 没有，替换为「今日已用」。                      */

import { useCallback, useEffect, useState } from 'react'
import { Loader2, RefreshCw, QrCode, UserPlus } from 'lucide-react'
import { api } from '../api'
import { useConfirm } from '../useConfirm'
import './AccountPool.css'

interface HubAccount {
  id: string
  nickname?: string
  status: string            // active | quarantine | disabled
  logged_in?: boolean
  available?: boolean
  quota_used?: number
  quota_limit?: number
  quota_remaining?: number
  total_used?: number
  consecutive_failures?: number
  cooldown_until?: string
  cooldown_reason?: string
  last_used_at?: string
  min_interval_sec?: number
}

/** 相对时间：3 分钟前 / 2 小时前 / 昨天 / 日期 */
function ago(iso?: string): string {
  if (!iso) return '—'
  const t = new Date(iso).getTime()
  if (!t || Number.isNaN(t)) return '—'
  const s = (Date.now() - t) / 1000
  if (s < 0) return '刚刚'
  if (s < 60) return '刚刚'
  if (s < 3600) return `${Math.floor(s / 60)} 分钟前`
  if (s < 86400) return `${Math.floor(s / 3600)} 小时前`
  if (s < 172800) return '昨天'
  return new Date(t).toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' })
}

/** 剩余冷却时长 */
function coolLeft(until?: string): string {
  if (!until) return ''
  const left = (new Date(until).getTime() - Date.now()) / 1000
  if (left <= 0) return ''
  if (left < 60) return `${Math.ceil(left)} 秒`
  if (left < 3600) return `${Math.round(left / 60)} 分钟`
  return `${(left / 3600).toFixed(1)} 小时`
}

export default function AccountPool({ onAdd }: { onAdd?: () => void }) {
  const askConfirm = useConfirm()
  const [accounts, setAccounts] = useState<HubAccount[]>([])
  const [online, setOnline] = useState(true)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState('')

  const load = useCallback(async () => {
    try {
      const r = await api.get('/api/hub/state')
      const list: HubAccount[] = (r.accounts || []).slice().sort(
        (a: HubAccount, b: HubAccount) =>
          a.id.localeCompare(b.id, undefined, { numeric: true }),
      )
      setAccounts(list)
      setOnline(true)
      setErr('')
    } catch (e) {
      // 合并成单端口后，hub 就跑在本进程里，不存在「去启动另一个 bat」这种情况。
      // 这里拿到的一定是真实错误（后端没起来 / 路由报错），原样显示才能定位。
      setOnline(false)
      setErr((e as Error)?.message || String(e))
    }
  }, [])

  useEffect(() => {
    load()
    const t = setInterval(load, 10000)   // 10 秒轮询，接近原项目的实时感
    return () => clearInterval(t)
  }, [load])

  const toggleAcc = async (id: string) => {
    setBusy(id)
    try { await api.post(`/api/hub/accounts/${id}/toggle`, {}) ; await load() } catch { /* ignore */ }
    setBusy('')
  }
  /* ⚠️ 2026-10-21：把后端已有的「解除冷却 / 隔离」接到前端。
     之前账号一旦被判定限流就会隔离 2 小时，用户只能干等；
     现在误判（比如额度用尽被当成风控）可以一键复位。 */
  const resetAcc = async (id: string) => {
    setBusy(id)
    try {
      await api.post(`/api/hub/accounts/${id}/reset`, {})
      await load()
    } catch { /* ignore */ }
    setBusy('')
  }
  /* 后端已有「批量刷新昵称」：调豆包取 screen_name，前端之前没入口 */
  const refreshNames = async () => {
    setBusy('names')
    try { await api.post('/api/hub/accounts/refresh-nicknames', {}) ; await load() } catch { /* ignore */ }
    setBusy('')
  }
  /* 删除账号：走 ConfirmDialog（原生 confirm 无法对齐设计，标题还带地址栏）。
     ⚠️ 文案带上账号 id —— 账号列表里常常只有一串 id，不说明的话用户无从判断。 */
  const delAcc = (id: string) => askConfirm.confirm({
    title: '删除账号',
    message: `确定要移除账号「${id}」吗？该账号的登录会话文件会一并删除，且无法恢复。`,
    onOk: async () => {
      setBusy(id)
      try { await api.del(`/api/hub/accounts/${id}`); await load() } catch { /* ignore */ }
      setBusy('')
    },
  })

  // ── 统计（对应原 loadOverview 的 6 个观测值）──
  const total = accounts.length
  const usable = accounts.filter(
    (a) => a.status === 'active' && a.logged_in && (a.quota_remaining ?? 0) > 0,
  ).length
  const cooling = accounts.filter((a) => a.status === 'quarantine').length
  const disabled = accounts.filter((a) => a.status === 'disabled').length
  const remSum = accounts.reduce((s, a) => s + (a.quota_remaining ?? 0), 0)
  const totSum = accounts.reduce((s, a) => s + (a.quota_limit ?? 0), 0)
  const usedSum = accounts.reduce((s, a) => s + (a.quota_used ?? 0), 0)

  if (!online) {
    return (
      <div className="acct-pool">
        <div className="box">
          <div className="empty">
            <div className="big">暂时读不到豆包账号</div>
            豆包 hub 已合并进本工作台（同一进程 · 8100 端口），不需要另外启动任何脚本。
            {err && <><br /><br />后端返回的错误原文：<code>{err}</code></>}
            <div className="mt-4">
              <button className="btn" onClick={load}>
                <RefreshCw size={13} /> 重新读取
              </button>
            </div>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="acct-pool">
      {/* ── 统计条 ── */}
      <div className="stats">
        <div className="stat"><div className="v">{total}</div><div className="k">账号总数</div></div>
        <div className="stat good"><div className="v">{usable}</div><div className="k">可用</div></div>
        <div className="stat warn"><div className="v">{cooling}</div><div className="k">冷却中</div></div>
        <div className="stat bad"><div className="v">{disabled}</div><div className="k">已禁用</div></div>
        <div className="stat">
          <div className="v">{remSum} / {totSum}</div>
          <div className="k">额度剩余 / 总额</div>
        </div>
        <div className="stat"><div className="v">{usedSum}</div><div className="k">今日已用</div></div>
      </div>

      {/* ── 账号表 ── */}
      <div className="box">
        <header>
          <h3>
            账号池
            <span className="hint">
              {accounts.length > 0
                ? `调度顺序 ${accounts.map((a) => a.id).join(' → ')}`
                : '还没有账号'}
            </span>
          </h3>
          <div className="grow" />
          <button className="xs ghost" title="从豆包重新识别各账号昵称"
                  disabled={busy === 'names'} onClick={() => refreshNames()}>
            {busy === 'names' ? <Loader2 size={12} className="animate-spin" /> : '刷新昵称'}
          </button>
          <button className="xs ghost" onClick={load}>
            <RefreshCw size={13} /> 刷新
          </button>
          <button className="xs primary" onClick={onAdd}>
            <UserPlus size={13} /> 添加账号
          </button>
        </header>

        {accounts.length === 0 ? (
          <div className="empty">
            <div className="big">账号池是空的</div>
            点击右上角「添加账号」，扫码登录一个豆包账号
          </div>
        ) : (
          <div className="tbl-wrap">
            <table className="acc">
              <thead>
                <tr>
                  <th className="mark" aria-hidden="true" />
                  <th>账号</th>
                  <th>状态</th>
                  <th>今日额度</th>
                  <th>累计 / 连败</th>
                  <th>最近使用</th>
                  <th className="c-acts" />
                </tr>
              </thead>
              <tbody>
                {accounts.map((a) => {
                  const remaining = a.quota_remaining ?? ((a.quota_limit || 0) - (a.quota_used || 0))
                  const limit = a.quota_limit || 0
                  const pct = limit > 0 ? Math.min(100, Math.round(((a.quota_used || 0) / limit) * 100)) : 0
                  const isOff = a.status === 'disabled'
                  const isCool = a.status === 'quarantine' || !!coolLeft(a.cooldown_until)
                  const cls = isOff ? 'off' : isCool ? 'cool' : ''

                  let tag = <span className="tag ok">可用</span>
                  if (isOff) tag = <span className="tag bad">已禁用</span>
                  else if (isCool) {
                    const left = coolLeft(a.cooldown_until)
                    tag = <span className="tag warn">冷却中{left ? ` · ${left}` : ''}</span>
                  } else if (!a.logged_in) tag = <span className="tag mute">未登录</span>
                  else if (remaining <= 0) tag = <span className="tag mute">额度用尽</span>

                  return (
                    <tr key={a.id} className={cls} title={`ID: ${a.id}`}>
                      {/* 健康色条：绿=可用 / 黄=冷却 / 红=禁用 */}
                      <td className="mark" aria-hidden="true"><i /></td>

                      <td className="who">
                        <div className="nm">{a.nickname || '未命名'}</div>
                        <div className="id">{a.id}</div>
                      </td>

                      <td>
                        {tag}
                        {isCool && a.cooldown_reason && (
                          <div className="hint">{a.cooldown_reason}</div>
                        )}
                      </td>

                      <td className="cred">
                        <div className="n">
                          {a.quota_used || 0}<span className="of">/{limit}</span>
                        </div>
                        <div className="bar"><i style={{ width: `${pct}%` }} /></div>
                      </td>

                      <td className="num">
                        {a.total_used || 0}{' '}
                        <span style={{ color: 'var(--ink-3)' }}>/</span>{' '}
                        <span style={{ color: (a.consecutive_failures || 0) > 0 ? 'var(--bad)' : 'inherit' }}>
                          {a.consecutive_failures || 0}
                        </span>
                      </td>

                      <td className="num" style={{ color: 'var(--ink-3)' }}>
                        {ago(a.last_used_at)}
                      </td>

                      <td className="acts">
                        <button className="xs ghost" disabled={busy === a.id} onClick={() => toggleAcc(a.id)}>
                          {busy === a.id
                            ? <Loader2 size={12} className="animate-spin" />
                            : (isOff ? '启用' : '禁用')}
                        </button>
                        {(a.status === 'quarantine' || !!coolLeft(a.cooldown_until)) && (
                          <button className="xs ghost" disabled={busy === a.id} title="解除冷却 / 隔离（误判风控时用）"
                                  onClick={() => resetAcc(a.id)}>
                            {busy === a.id ? <Loader2 size={12} className="animate-spin" /> : '解除隔离'}
                          </button>
                        )}
                        <button className="xs ghost danger" disabled={busy === a.id} onClick={() => delAcc(a.id)}>
                          移除
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {askConfirm.dialog()}
    </div>
  )
}
