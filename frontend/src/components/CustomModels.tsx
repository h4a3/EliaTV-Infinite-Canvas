/* 供应商模型设置 —— 布局 1:1 参考产品截图：
   主界面 = 左侧已配置供应商列表 + 右侧该供应商详情（Base URL / Key / 已接入模型）；
   点「+ 添加供应商」进入预设目录页（智谱 / 其他分组），选中后自动填好 Base URL。

   供应商是**视图层概念**：底层仍是「模型」列表，按 base_url 分组而来。
   这样不用改数据结构，也能得到和参考图一致的交互。                     */

import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft, Check, ChevronDown, ChevronRight, Gauge, Loader2, Pencil, Plus, Radar, RefreshCw, RotateCcw,
  Trash2, X, Zap, Sparkles,
} from 'lucide-react'
import { api } from '../api'
import { CUSTOM_MODELS_CACHE_KEY } from '../store'
import { probeSpeed, probeSpeedAll } from '../chatStream'
import { useConfirm } from '../useConfirm'

interface CustomModel {
  id: string
  name: string
  kind: string
  base_url: string
  api_key: string
  api_key_set?: boolean
  model: string
  note?: string
  use_env_proxy?: boolean
  /** 渠道分层（后端按 base_url 推断/显式存储）：free | local | api */
  tier?: string
}

interface PresetItem {
  id: string; name: string; base_url: string; icon: string
}
interface PresetGroup { group: string; items: PresetItem[]; tier?: string; note?: string }

/** 一个供应商 = 一个 base_url（可能挂了多个模型） */
interface Provider {
  key: string            // base_url 作为唯一标识
  label: string          // 显示名（取第一个模型的 name）
  icon: string           // 徽标字符
  models: CustomModel[]
  apiKeySet: boolean
}

const EMPTY: Omit<CustomModel, 'id'> = {
  name: '', kind: 'image', base_url: '', api_key: '', model: '', note: '',
}

/** 从 base_url 猜一个徽标字符 */
function guessMark(base: string): string {
  if (!base) return '·'
  try {
    const h = new URL(base).hostname.replace(/^www\./, '')
    const first = h.split('.')[0] || h
    return first.slice(0, 2).toUpperCase()
  } catch { return base.slice(0, 2).toUpperCase() }
}

/**
 * `only` 决定这块面板显示哪些渠道（对齐 BeefTV 的渠道分层）：
 *   · 'free-local' → tier 为 free / local 的（免费额度 + 本机部署）
 *   · 'api'        → tier 为 api 的（自己买 Key 导入的）
 * 不传 = 全显示（老调用方/其它地方不受影响）。
 */
export default function CustomModels({ only }: { only?: 'free-local' | 'api' } = {}) {
  const askConfirm = useConfirm()
  const [items, setItems] = useState<CustomModel[]>([])
  const [presets, setPresets] = useState<PresetGroup[]>([])
  const [sel, setSel] = useState<string>('')        // 选中的 provider key
  const [picking, setPicking] = useState(false)      // 是否在「添加供应商」页
  const [form, setForm] = useState<Omit<CustomModel, 'id'> | null>(null)  // 非 null = 打开配置表单

  const [busy, setBusy] = useState('')
  const [detecting, setDetecting] = useState(false)
  const [detectMsg, setDetectMsg] = useState('')
  const [msg, setMsg] = useState('')

  const load = useCallback(async () => {
    try {
      const r = await api.get('/api/custom-models')
      const list: CustomModel[] = r.models || []
      setItems(list)
      try {
        // ⚠️ 只缓存展示用字段，别把 base_url / api_key 之类写进 localStorage
        localStorage.setItem(CUSTOM_MODELS_CACHE_KEY, JSON.stringify(
          list.map((m) => ({ id: m.id, name: m.name, model: m.model, kind: m.kind })),
        ))
      } catch { /* ignore */ }
      if (list.length) {
        // 默认选中第一个（或已失效时回退到第一个）
        setSel((s) => (s && list.some((m) => m.base_url === s) ? s : (list[0]?.base_url || '')))
      } else {
        setSel('')
      }
    } catch { /* ignore */ }
  }, [])
  useEffect(() => { load() }, [load])

  // ── 限流状态（Python 限流层 + 豆包账号池）───────────────────────────
  //  轮询是因为「冷却剩余秒数」一直在变；只在面板开着时轮询，关掉就停。
  const [stats, setStats] = useState<{ limiters: any[]; hub: any }>({ limiters: [], hub: {} })
  useEffect(() => {
    let stop = false
    const tick = async () => {
      try {
        const r = await api.get('/api/chat/upstream-stats')
        if (!stop) setStats({ limiters: r.limiters || [], hub: r.hub || {} })
      } catch { /* ignore */ }
      if (!stop) setTimeout(tick, 3000)
    }
    tick()
    return () => { stop = true }
  }, [])

  /** 某个模型当前的限流状态（限流维度是 `base_url#model`） */
  const limiterOf = (m: { base_url: string; model: string }) =>
    stats.limiters.find((x: any) => x.key === `${(m.base_url || '').replace(/\/+$/, '')}#${m.model}`)

  const resetLimits = async () => {
    await api.post('/api/chat/upstream-reset', {})
    const r = await api.get('/api/chat/upstream-stats')
    setStats({ limiters: r.limiters || [], hub: r.hub || {} })
  }





  const loadPresets = async () => {
    try {
      const r = await api.get('/api/custom-models/presets')
      setPresets(r.groups || [])
    } catch { /* ignore */ }
  }

  // 按本板块的 tier 过滤（只有传了 only 才过滤）
  const scoped = useMemo(() => {
    if (!only) return items
    return items.filter((m) => {
      const t = m.tier || 'api'
      return only === 'free-local' ? (t === 'free' || t === 'local') : t === 'api'
    })
  }, [items, only])

  // 按 base_url 分组成供应商
  const providers: Provider[] = useMemo(() => {
    const map = new Map<string, Provider>()
    for (const m of scoped) {
      const k = m.base_url || '(未填 Base URL)'
      let p = map.get(k)
      if (!p) {
        p = { key: k, label: m.name || guessMark(m.base_url), icon: guessMark(m.base_url),
               models: [], apiKeySet: false }
        map.set(k, p)
      }
      p.models.push(m)
      p.apiKeySet = p.apiKeySet || !!m.api_key_set
      // 显示名优先用不带版本号的（供应商名），否则取第一个
      if (!/\d+\.\d+/.test(m.name)) p.label = m.name
    }
    return [...map.values()]
  }, [scoped])

  // 不再往列表里「捆绑」一个虚拟的 DeepSeek 供应商。
  // DeepSeek 现在和别家一样，是通过「检测并导入」进来的真实外接模型
  // （base_url = https://api.deepseek.com/v1），会按base_url 自动归到
  // 列表里的那一个分组里 —— 不需要额外的虚拟条目。
  const allProviders = providers
  const cur = providers.find((p) => p.key === sel) || null

  // ── 操作 ───────────────────────────────────────────────────────────────
  const save = async () => {
    if (!form) return
    if (!form.base_url.trim() || !form.model.trim()) { setMsg('Base URL 和模型名必填'); return }
    setBusy('save')
    try {
      /* ⚠️ 之前不管新增还是编辑都走 POST → 编辑会**新增一条重复模型**。
         现在按有没有 id 区分：编辑走 PUT /api/custom-models/{id}。 */
      if ((form as any).id) await api.put(`/api/custom-models/${(form as any).id}`, form)
      else await api.post('/api/custom-models', form)
      await load()
      setForm(null); setMsg('')
    } catch (e) { setMsg(`保存失败：${(e as Error).message}`) }
    setBusy('')
  }
  const edit = (m: CustomModel) => {
    setForm({ ...m, api_key: '' })   // 空 = 不修改
    setMsg('')
  }
  const remove = (m: CustomModel) => askConfirm.confirm({
    title: '删除模型',
    message: `确定要删除模型「${m.name || m.model}」吗？删除后该模型将不再出现在选择列表中。`,
    onOk: async () => {
      setBusy(m.id); setMsg('')
      try {
        await api.del(`/api/custom-models/${m.id}`)
        await load()
        setMsg(`已删除「${m.name || m.model}」`)
      } catch (e) {
        // 之前这里是 catch { ignore }，失败被静默吞掉 —— 用户点删除没反应，
        // 看起来就是「删除不了」。必须把错误原文显示出来。
        setMsg(`删除失败：${(e as Error).message || e}`)
      }
      setBusy('')
    },
  })

  /** 删除整个供应商（该 base_url 下的全部模型）。
   *  ⚠️ 这是**批量删除**，正文必须写清「会连带删掉几个模型」——
   *     只说「删除供应商」会让用户以为只删一项。 */
  const removeProvider = (p: Provider) => askConfirm.confirm({
    title: '删除供应商',
    message: `确定要删除供应商「${p.label}」吗？其下的 ${p.models.length} 个模型会一并删除，且无法恢复。`,
    onOk: async () => {
      setBusy(`p-${p.key}`); setMsg('')
      const failed: string[] = []
      for (const m of p.models) {
        try { await api.del(`/api/custom-models/${m.id}`) }
        catch (e) { failed.push(`${m.name || m.model}: ${(e as Error).message || e}`) }
      }
      await load()
      setMsg(failed.length
        ? `部分删除失败（${failed.length}/${p.models.length}）：` + failed.join('；')
        : `已删除供应商「${p.label}」及 ${p.models.length} 个模型`)
      setBusy('')
    },
  })
  const test = async (m: CustomModel) => {
    setBusy(`t-${m.id}`); setMsg('')
    try {
      const r = await api.post(`/api/custom-models/${m.id}/test`, {})
      setMsg(`${m.name}：${r.ok ? '✅ ' : '❌ '}${r.message}`)
    } catch (e) { setMsg(`${m.name}：❌ ${(e as Error).message}`) }
    setBusy('')
  }

  /**
   * 测速：真的发一个极短的流式请求，量「首字延迟」与「输出速度」。
   *
   * 与上面的「测连通」区别：测连通只看**能不能调通**（一句话的响应），
   * 测速看**快不快** —— 首字延迟决定体感，tokens/s 决定长回答要等多久。
   * 结果存在后端（data/model_speed.json），AI 对话栏的模型面板也会读它。
   */
  const [speeds, setSpeeds] = useState<Record<string, any>>({})
  const speedOf = async (m: CustomModel) => {
    setBusy(`s-${m.id}`); setMsg('')
    try {
      const r = await probeSpeed(`custom:${m.id}`)
      setSpeeds((p) => ({ ...p, [`custom:${m.id}`]: r }))
      if (r.ok) {
        const ft = r.first_token_ms != null ? `首字 ${(r.first_token_ms / 1000).toFixed(1)}s` : '首字未测到'
        const sp = r.tokens_per_sec ? `${r.tokens_per_sec} tok/s` : '速度未测到'
        setMsg(`${m.name}：${ft} · ${sp} · 总耗时 ${(r.total_ms / 1000).toFixed(1)}s`)
      } else {
        setMsg(`${m.name}：❌ 测速失败 —— ${r.error || '未知原因'}`)
      }
    } catch (e) { setMsg(`${m.name}：❌ 测速失败 —— ${(e as Error).message}`) }
    setBusy('')
  }

  /**
   * 一键测速：把这个供应商下的模型**并发**测一遍，按速度排序。
   *
   * 比逐个点「测速」快一个数量级（后端限流 4 路并发），也顺手回答了
   * 「该用哪个模型」—— 排第一的通常就是又快又便宜的。
   * 只测对话模型：图片/视频是异步任务、耗时以秒到分钟计，首字延迟没有参考意义。
   */
  const speedAll = async () => {
    if (!cur) return
    setBusy('speed-all'); setMsg('正在并发测速，请稍候…')
    try {
      const r = await probeSpeedAll({ baseUrl: cur.key, kind: 'chat' })
      const next: Record<string, any> = {}
      for (const row of (r.results || [])) next[row.key] = row
      setSpeeds((p) => ({ ...p, ...next }))
      const okRows = (r.results || []).filter((x: any) => x.ok)
      if (!okRows.length) {
        setMsg(`⚠️ ${r.message || '没有测到'}：这个供应商下的对话模型都调不通`)
      } else {
        // 前三名报一下名次，其余只给个汇总
        const top = okRows.slice(0, 3).map((x: any, i: number) => {
          const sp = x.tokens_per_sec ? `${x.tokens_per_sec} tok/s`
            : (x.speed_note || '速度未测到')
          const ft = x.first_token_ms != null ? `首字 ${(x.first_token_ms / 1000).toFixed(1)}s` : ''
          return `${i + 1}. ${x.name}（${sp}${ft ? '，' + ft : ''}）`
        })
        setMsg(`测速完成：${okRows.length}/${(r.results || []).length} 可用 —— ${top.join('；')}`)
      }
    } catch (e) { setMsg(`一键测速失败：${(e as Error).message}`) }
    setBusy('')
  }

  // ── 添加供应商页 ────────────────────────────────────────────────────────
  const openPicker = async () => { setPicking(true); setMsg(''); await loadPresets() }

  /** 自动检测：拿当前表单里的 Base URL / Key 去问上游要模型列表，再批量导入 */
  const doDetect = async () => {
    const base = (form?.base_url || providers[0]?.key || '').trim()
    const key = (form?.api_key || '').trim()
    if (!base) { setDetectMsg('请先在「编辑」里填好 Base URL 与 API Key'); return }
    setDetecting(true); setDetectMsg('')
    try {
      const r = await api.post('/api/custom-models/detect',
        { base_url: base, api_key: key, import_all: true })
      if (!r.ok) { setDetectMsg(`检测失败：${r.error}`); return }
      const im = r.imported || { added: 0, skipped: 0 }
      setDetectMsg(`检测到 ${r.found} 个模型，新增导入 ${im.added} 个` +
        (im.skipped ? `，已存在跳过 ${im.skipped} 个` : ''))
      await load()
    } catch (e) {
      setDetectMsg(`检测异常：${(e as Error).message}`)
    }
    setDetecting(false)
  }
  const choosePreset = (it: PresetItem, groupTier?: string) => {
    // 带上分层：免费/本地组建的供应商直接落到第一个板块里（tier 由后端存）
    setForm({ ...EMPTY, base_url: it.base_url, name: it.base_url ? '' : '',
              note: it.name, tier: groupTier || 'api' })
    setPicking(false)
  }

  const f = 'w-full px-2.5 py-1.5 text-[12px] rounded-lg border border-[var(--c-border)] bg-[var(--c-surface)] text-[var(--c-fg)]'
  const btn = 'btn'

  // ── 协议插件（声明式 manifest：加供应商只需写 JSON，不改代码）────────
  const [plugins, setPlugins] = useState<{
    id: string; name: string; capabilities: string[]; baseUrl: string
    description: string; parameterCount: number; hasValidations: boolean
  }[]>([])
  const loadPlugins = useCallback(async () => {
    try {
      const r = await api.get('/api/custom-models/protocol-plugins')
      setPlugins(r.plugins || [])
    } catch { /* ignore */ }
  }, [])
  useEffect(() => { void loadPlugins() }, [loadPlugins])

  // ── 添加供应商（预设目录）────────────────────────────────────────────────
  if (picking) {
    return (
      <section className="rounded-xl border border-[var(--c-border)] overflow-hidden">
        <header className="flex items-center gap-2 px-4 py-2.5 border-b border-[var(--c-border)] bg-[var(--c-subtle)]">
          <button className={btn + ' !px-1.5 !py-0.5'} onClick={() => setPicking(false)}>
            <ArrowLeft size={14} />
          </button>
          <span className="text-[13px] font-medium text-[var(--c-fg)]">添加供应商</span>
        </header>
        <div className="max-h-[520px] overflow-y-auto p-4 space-y-5">
          {presets.filter((g) => !only || (only === 'free-local'
            ? (g.tier === 'free' || g.tier === 'local')
            : (g.tier || 'api') === 'api')).map((g) => (
            <div key={g.group}>
              <div className="mb-2 text-[11.5px] text-[var(--c-fg-5)]">{g.group}</div>
              <div className="grid grid-cols-2 gap-2">
                {g.items.map((it) => (
                  <button key={it.id}
                          className="flex items-center gap-2.5 rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] px-3 py-2.5 text-left hover:border-[var(--c-border-hover)] transition"
                          onClick={() => choosePreset(it, g.tier)}>
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[var(--c-subtle)] border border-[var(--c-border)] text-[12px] font-semibold text-[var(--c-fg)]">
                      {it.icon}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-[12.5px] text-[var(--c-fg)]">
                      {it.name}
                    </span>
                    <ChevronRight size={14} className="shrink-0 text-[var(--c-fg-5)]" />
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>
    )
  }

  // ── 主界面：左列表 + 右详情 ─────────────────────────────────────────────
  return (
    <section className="space-y-3">
      <div className="flex items-center gap-2">
        {/* 板块化展示时（传了 only），标题由外层 section 给，这里不再重复一遍 */}
        {only ? <div className="flex-1" /> : (
          <div className="min-w-0 flex-1">
            <div className="text-[13px] font-medium text-[var(--c-fg)]">模型设置</div>
            <div className="mt-0.5 text-[11px] text-[var(--c-fg-5)]">
              管理自定义模型供应商，配置后可在聊天时选择使用。
            </div>
          </div>
        )}
        <button className={btn + ' !px-2 !py-1'} title="刷新" onClick={load}>
          <RefreshCw size={13} />
        </button>
        <button className={btn + ' !px-2.5 !py-1'} onClick={openPicker}>
          <Plus size={13} /> 添加供应商
        </button>
      </div>

      {/* 协议插件：这些供应商的行为写在 plugins/<id>/manifest.json 里，
          加/改供应商只写 JSON，不动代码 */}
      {!only && plugins.length > 0 && (
        <div className="rounded-lg border border-[var(--c-border)] bg-[var(--c-subtle)] p-2.5">
          <div className="mb-1.5 flex items-center gap-1.5">
            <Sparkles size={12} className="text-[var(--c-accent)]" />
            <span className="text-[11.5px] font-medium text-[var(--c-fg-2)]">
              声明式协议插件（{plugins.length}）
            </span>
            <span className="text-[10.5px] text-[var(--c-fg-5)]">
              在<code className="mx-0.5">plugins/&lt;id&gt;/manifest.json</code> 里描述请求与响应，新增供应商无需改代码
            </span>
            <div className="flex-1" />
            <button className={btn + ' !px-1.5 !py-0.5'} title="重载插件目录"
                    onClick={async () => {
                      await api.post('/api/custom-models/protocol-plugins/reload', {})
                      await loadPlugins()
                    }}>
              <RefreshCw size={11} />
            </button>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {plugins.map((p) => (
              <span key={p.id}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[var(--c-border)] bg-[var(--c-surface)] px-2 py-1 text-[11px]"
                    title={p.description || p.baseUrl}>
                <b className="font-medium text-[var(--c-fg)]">{p.name}</b>
                <span className="rounded bg-[var(--c-info-bg)] px-1 py-px text-[9.5px] text-[var(--c-accent-text)]">
                  {p.capabilities.join('/')}
                </span>
                <span className="text-[10px] text-[var(--c-fg-5)]">
                  {p.parameterCount} 参数{p.hasValidations ? ' · 含校验' : ''}
                </span>
              </span>
            ))}
          </div>
        </div>
      )}

      {/* 渠道卡片列表 —— 对齐 BeefTV：**一个渠道一张卡，点开原地展开**，
          不做「左列表 + 右详情」分栏（那种管理后台式的布局，右侧永远是另一个人）。
          卡片头带 Base URL 与模型数，扫一眼就能定位渠道，供应商多了也不难找。 */}
      <div className="overflow-hidden rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)]">
        {allProviders.length === 0 && (
          <p className="py-10 text-center text-[12px] text-[var(--c-fg-5)]">
            还没有渠道。点右上角「添加供应商」接一个。
          </p>
        )}
        {allProviders.map((p) => {
          const open = sel === p.key
          return (
          <div key={p.key} className="border-t border-[var(--c-border)] first:border-t-0">
            <button className="flex w-full items-center gap-2.5 px-4 py-3 text-left transition hover:bg-[var(--c-subtle)]"
                    onClick={() => setSel(open ? '' : p.key)}>
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[var(--c-border)] bg-[var(--c-subtle)] text-[11px] font-semibold text-[var(--c-fg)]">
                {p.icon}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] text-[var(--c-fg)]">{p.label}</span>
                <span className="mt-0.5 block truncate text-[11px] text-[var(--c-fg-5)]">
                  {p.key} · {p.models.length} 个模型
                </span>
              </span>
              <span className={`shrink-0 rounded px-1.5 py-0.5 text-[10.5px] ${
                p.apiKeySet ? 'bg-[var(--c-ok-bg)] text-[var(--c-ok)]'
                            : 'bg-[var(--c-warn-bg)] text-[var(--c-warn)]'}`}>
                {p.apiKeySet ? '密钥已配置' : '缺密钥'}
              </span>
              <ChevronDown size={14}
                           className={`shrink-0 text-[var(--c-fg-5)] transition ${open ? 'rotate-180' : ''}`} />
            </button>
            {open && cur && (
            /* 供应商详情 */
            <div className="border-t border-[var(--c-border)] px-4 py-3.5">
            <div className="space-y-3.5">
              <div className="flex items-center gap-2.5">
                <div className="flex-1" />
                <button className={btn + ' !px-2.5 !py-1 text-[12px]'}
                        onClick={() => removeProvider(cur)}
                        disabled={busy === `p-${cur.key}`}
                        title="删除该供应商及其下全部模型">
                  {busy === `p-${cur.key}`
                    ? <Loader2 size={13} className="animate-spin" />
                    : <><Trash2 size={13} /> 删除供应商</>}
                </button>
              </div>

              <div className="space-y-1 text-[11.5px]">
                <div className="flex gap-2">
                  <span className="w-16 shrink-0 text-[var(--c-fg-5)]">Base URL</span>
                  <span className="min-w-0 flex-1 break-all text-[var(--c-fg-2)]">{cur.key}</span>
                </div>
                <div className="flex gap-2">
                  <span className="w-16 shrink-0 text-[var(--c-fg-5)]">API Key</span>
                  <span className="text-[var(--c-fg-2)]">
                    {cur.apiKeySet ? '已配置' : '未配置'}
                  </span>
                </div>
              </div>

              <div>
                {/* 豆包账号池额度（它走 hub 进程内直连、**不经过** Python 限流层，
                    所以单独显示，不能和下面的 per-model 限流混在一起） */}
                {stats.hub?.total > 0 && (
                  <div className="mb-2 flex items-center gap-2 rounded-md border border-[var(--c-border)] bg-[var(--c-subtle)] px-2.5 py-1.5 text-[11px] text-[var(--c-fg-4)]">
                    <span>豆包账号池：可用 {stats.hub.available}/{stats.hub.total}</span>
                    {stats.hub.accounts?.filter((a: any) => !a.available).map((a: any) => (
                      <span key={a.id} className="text-[var(--c-warn)]">
                        {a.id} {a.cooldown_remaining != null && a.cooldown_remaining > 0
                          ? `冷却 ${Math.ceil(a.cooldown_remaining)}s`
                          : (a.cooldown_reason || '不可用')}
                      </span>
                    ))}
                  </div>
                )}
                <div className="mb-2 flex items-center gap-2">
                  <span className="text-[11.5px] text-[var(--c-fg-5)]">
                    已接入模型（{cur.models.length}）
                  </span>
                  {stats.limiters.length > 0 && (
                    <button className={btn + ' !px-2 !py-0.5 text-[11px]'}
                            title="清空本机所有限流状态（并发闸门、冷却倒计时、限流计数）"
                            onClick={() => resetLimits()}>
                      <RotateCcw size={11} /> 重置限流状态
                    </button>
                  )}
                  <div className="flex-1" />
                  {/* 一键测速：把这个供应商下的对话模型并发测一遍并排序 */}
                  <button className={btn + ' !px-2 !py-0.5 text-[11px]'}
                          title="把这个供应商下的对话模型全部并发测速，并按速度排序"
                          disabled={busy === 'speed-all'}
                          onClick={() => speedAll()}>
                    {busy === 'speed-all'
                      ? <Loader2 size={11} className="animate-spin" />
                      : <Gauge size={11} />}
                    一键测速
                  </button>
                  <button className={btn + ' !px-2 !py-0.5 text-[11px]'}
                          onClick={() => setForm({ ...EMPTY, base_url: cur.key })}>
                    <Plus size={12} /> 添加模型
                  </button>
                </div>
                <div className="space-y-2">
                  {/* 测过的对话模型按速度从快到慢排前面 —— 一键测速之后
                      「该用哪个」一眼可见；没测过的保持原顺序在后面。 */}
                  {(() => {
                    const rank = (m: CustomModel) => {
                      const sp = speeds[`custom:${m.id}`]
                      if (!sp || !sp.ok) return 2
                      return sp.tokens_per_sec ? 0 : 1
                    }
                    const tps = (m: CustomModel) => -(speeds[`custom:${m.id}`]?.tokens_per_sec || 0)
                    const sorted = [...cur.models].sort((a, b) =>
                      rank(a) - rank(b) || tps(a) - tps(b))
                    return sorted.map((m) => (
                    <div key={m.id}
                         className="flex items-center gap-2.5 rounded-lg border border-[var(--c-border)] bg-[var(--c-subtle)] px-3 py-2">
                      <span className="rounded px-1.5 py-0.5 text-[10px]"
                            style={{ background: 'var(--c-info-bg)', color: 'var(--c-accent-text)' }}>
                        {m.kind === 'video' ? '视频' : m.kind === 'chat' ? '对话'
                          : m.kind === 'audio' ? '音频' : '图片'}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[12.5px] text-[var(--c-fg)]">{m.name || m.model}</span>
                        <span className="block truncate text-[10.5px] text-[var(--c-fg-5)]">
                          {m.model}
                          {/* 测速结果就地显示这一行 —— 不用切到别处去看 */}
                          {(() => {
                            const sp = speeds[`custom:${m.id}`]
                            if (!sp) return null
                            if (!sp.ok) return <span className="text-[var(--c-danger)]"> · 测速失败</span>
                            const bits: string[] = []
                            if (sp.first_token_ms != null) bits.push(`首字 ${(sp.first_token_ms / 1000).toFixed(1)}s`)
                            if (sp.tokens_per_sec) bits.push(`${sp.tokens_per_sec} tok/s`)
                            return bits.length ? (
                              <span className="text-[var(--c-accent-text)]"> · {bits.join(' · ')}</span>
                            ) : null
                          })()}
                          {/* 限流状态：并发 x/y、冷却剩余、最近被限流次数 */}
                          {(() => {
                            const lm = limiterOf(m)
                            if (!lm) return null
                            const bits: string[] = []
                            if (lm.inflight > 0) bits.push(`并发 ${lm.inflight}/${lm.max_concurrent}`)
                            if (lm.cooldown_remaining > 0) bits.push(`冷却 ${Math.ceil(lm.cooldown_remaining)}s`)
                            if (lm.throttle_events > 0) bits.push(`限流 ${lm.throttle_events} 次`)
                            if (lm.queue_depth > 0) bits.push(`排队 ${lm.queue_depth}`)
                            if (!bits.length) return null
                            const cooling = lm.cooldown_remaining > 0
                            return (
                              <span className={cooling ? 'text-[var(--c-warn)]' : 'text-[var(--c-fg-4)]'}>
                                {' · '}{bits.join(' · ')}
                              </span>
                            )
                          })()}
                        </span>
                      </span>
                      <button className={btn + ' !px-2 !py-0.5 text-[11px]'}
                              title="只看能不能调通"
                              onClick={() => test(m)} disabled={busy === `t-${m.id}`}>
                        {busy === `t-${m.id}` ? <Loader2 size={11} className="animate-spin" /> : <Zap size={11} />}
                        测连通
                      </button>
                      <button className={btn + ' !px-2 !py-0.5 text-[11px]'}
                              title="实测首字延迟与输出速度（会消耗一点额度）"
                              onClick={() => speedOf(m)} disabled={busy === `s-${m.id}`}>
                        {busy === `s-${m.id}`
                          ? <Loader2 size={11} className="animate-spin" />
                          : <Gauge size={11} />}
                        测速
                      </button>
                      <button className={btn + ' !px-1.5 !py-0.5'} onClick={() => edit(m)}>
                        <Pencil size={12} />
                      </button>
                      <button className="node-toolbar-btn danger" onClick={() => remove(m)}
                              disabled={busy === m.id}>
                        <Trash2 size={12} />
                      </button>
                    </div>
                    ))
                  })()}
                </div>
              </div>
            </div>
            </div>
            )}
          </div>
          )
        })}
      </div>

      {msg && <p className="text-[11.5px] text-[var(--c-fg-4)]">{msg}</p>}
      {askConfirm.dialog()}

      {/* ── 模型表单（新增 / 编辑）──────────────────────────────────────
          ⚠️ 2026-10-21 发现：这个表单**从来没被渲染过** —— 「添加模型 / 编辑」
          点了毫无反应，后端明明有 POST/PUT 接口（= 后端功能没接进前端）。
          ✅ 这里补上完整表单，并且**类型可选**：
             类型决定它出现在哪儿（图片模型→图片节点、视频模型→视频节点、
             对话模型→文本节点、音频模型→音频节点），
             视频模型必须选「视频」，才会出现在视频节点的模型列表里。 */}
      {form && (
        <div className="fixed inset-0 z-[75] flex items-center justify-center bg-black/55 p-6"
             onMouseDown={(e) => { if (e.target === e.currentTarget) setForm(null) }}>
          <div className="nodrag w-[520px] rounded-2xl border border-[var(--c-border)]
                          bg-[var(--c-surface)] p-5 shadow-2xl">
            <div className="mb-4 flex items-center">
              <span className="text-[14px] font-medium text-[var(--c-fg)]">
                {(form as any).id ? '编辑模型' : '添加模型'}
              </span>
              <button onClick={() => setForm(null)}
                      className="ml-auto rounded-lg p-1 text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]">
                <X size={15} />
              </button>
            </div>

            <div className="space-y-3">
              {/* 类型 */}
              <div>
                <div className="mb-1.5 text-[12px] text-[var(--c-fg-4)]">类型</div>
                <div className="flex gap-1.5">
                  {([['image', '图片'], ['video', '视频'], ['chat', '对话'], ['audio', '音频']] as const).map(([k, label]) => (
                    <button key={k}
                            onClick={() => setForm((f) => (f ? { ...f, kind: k } : f))}
                            className={`rounded-lg border px-3 py-1.5 text-[12.5px] transition ${
                              form.kind === k
                                ? 'border-[var(--c-accent)] bg-[var(--c-info-bg)] text-[var(--c-accent-text)]'
                                : 'border-[var(--c-border)] text-[var(--c-fg-3)] hover:bg-[var(--c-hover)]'}`}>
                      {label}
                    </button>
                  ))}
                </div>
                <div className="mt-1 text-[11px] text-[var(--c-fg-5)]">
                  类型决定这个模型出现在哪类节点里：视频模型要选「视频」，视频节点才会列出它。
                </div>
              </div>

              {([['name', '显示名', '例如 GPT Image 2.5'],
                  ['model', '模型名', '例如 gpt-image-2.5-flare（要和上游一致）'],
                  ['base_url', 'Base URL', '例如 https://api.example.com/v1'],
                  ['api_key', 'API Key', '编辑时留空 = 不修改'],
                  ['note', '备注', '可选']] as const).map(([key, label, ph]) => (
                <label key={key} className="block">
                  <div className="mb-1 text-[12px] text-[var(--c-fg-4)]">{label}</div>
                  <input
                    value={(form as any)[key] || ''}
                    placeholder={ph}
                    onChange={(e) => setForm((f) => (f ? { ...f, [key]: e.target.value } : f))}
                    className="w-full rounded-lg border border-[var(--c-border)] bg-[var(--c-app)]
                               px-2.5 py-1.5 text-[12.5px] text-[var(--c-fg)] outline-none
                               focus:border-[var(--c-accent)]" />
                </label>
              ))}
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <button onClick={() => setForm(null)}
                      className="rounded-lg border border-[var(--c-border)] px-3 py-1.5 text-[12.5px] text-[var(--c-fg-3)]">
                取消
              </button>
              <button onClick={() => void save()} disabled={busy === 'save'}
                      className="rounded-lg bg-[var(--c-fg)] px-3.5 py-1.5 text-[12.5px] text-[var(--c-app)]
                                 disabled:opacity-50">
                {busy === 'save' ? '保存中…' : '保存'}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}