import { useEffect, useMemo, useState } from 'react'
import RefAtlasBoard from './RefAtlasBoard'
import {
  Check, ExternalLink, Heart, Loader2, Maximize2, Palette, Search, Star, X,
} from 'lucide-react'

/** 后端代理返回的精简风格条目（见 backend/routers/styles.py） */
export type StyleItem = {
  id: string
  code: string
  name: string
  category: string
  tags: string[]
  summary: string
  prompt: string
  ratio: string
  author: string
  heat: number
  thumb: string
  image: string
  /** 可选的中文风格名：只做显示与检索参考，不参与提示词。
   *  ⚠️ `name` 保持**英文原样** —— 那是喂给生图模型的提示词骨架，不能翻译。
   *  当前上游（malongan/style-source）没有这个字段，留着是为了以后接入
   *  其它风格源时不必再改前端。 */
  nameCn?: string
  /** 是否标注「商用」。上游 malongan 未声明许可证 → false，不显示角标。 */
  commercial?: boolean
  license?: string
  source?: string
}

type Tab = 'square' | 'fav' | 'recent'

const TABS: [Tab, string][] = [
  ['square', '风格广场'],
  ['fav', '我的收藏'],
  ['recent', '最近使用'],
]

const FAV_KEY = 'style-favs'
const RECENT_KEY = 'style-recent'

export default function StyleLibrary({ onClose, onInsert }: {
  onClose: () => void
  /** 把参考图插入画布（由 Editor 提供） */
  onInsert?: (style: StyleItem, url: string) => void
}) {
  const [items, setItems] = useState<StyleItem[]>([])
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState('')
  const [tab, setTab] = useState<Tab>('square')
  /* 板块（用户 2026-11-12）：风格 / 姿态图鉴 / 衣装图鉴
     —— 后两个来自 GitHub 的 RuiC-PoseAtlas（姿态 288 组、衣装 1407 套）。 */
  const [board, setBoard] = useState<'style' | 'poses' | 'costumes'>('style')
  const [cat, setCat] = useState('推荐')
  const [q, setQ] = useState('')
  const [favs, setFavs] = useState<string[]>(() => {
    try { return JSON.parse(localStorage.getItem(FAV_KEY) || '[]') } catch { return [] }
  })
  const [recent, setRecent] = useState<string[]>(() => {
    try { return JSON.parse(localStorage.getItem(RECENT_KEY) || '[]') } catch { return [] }
  })
  const [onlyUsable, setOnlyUsable] = useState(false)
  const [detail, setDetail] = useState<StyleItem | null>(null)
  const [copied, setCopied] = useState('')

  useEffect(() => {
    let alive = true
    fetch('/api/styles')
      .then((r) => r.json())
      .then((d: any) => {
        if (!alive) return
        if (d?.error) setErr(String(d.error))
        setItems(Array.isArray(d?.styles) ? d.styles : [])
      })
      .catch((e) => { if (alive) setErr(String(e)) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [])

  const persist = (k: string, v: unknown) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* ignore */ } }

  const toggleFav = (id: string) => {
    setFavs((f) => { const n = f.includes(id) ? f.filter((x) => x !== id) : [id, ...f]; persist(FAV_KEY, n); return n })
  }
  const markRecent = (id: string) => {
    setRecent((r) => { const n = [id, ...r.filter((x) => x !== id)].slice(0, 40); persist(RECENT_KEY, n); return n })
  }

  const categories = useMemo(() => {
    const set = new Set(items.map((s) => s.category).filter(Boolean))
    return ['推荐', ...[...set].sort()]
  }, [items])

  const list = useMemo(() => {
    const kw = q.trim().toLowerCase()
    let src = items
    if (tab === 'fav') src = src.filter((s) => favs.includes(s.id))
    if (tab === 'recent') src = recent.map((id) => items.find((s) => s.id === id)).filter(Boolean) as StyleItem[]
    if (tab === 'square' && cat !== '推荐') src = src.filter((s) => s.category === cat)
    if (onlyUsable) src = src.filter((s) => !!s.prompt)
    if (kw) {
      src = src.filter((s) =>
        s.name.toLowerCase().includes(kw) ||
        (s.nameCn ?? '').toLowerCase().includes(kw) ||
        s.author.toLowerCase().includes(kw) ||
        s.prompt.toLowerCase().includes(kw) ||
        (s.code ?? '').toLowerCase().includes(kw) ||
        s.tags.some((t) => t.toLowerCase().includes(kw)))
    }
    return src
  }, [items, tab, cat, q, favs, recent, onlyUsable])

  const use = async (s: StyleItem) => {
    markRecent(s.id)
    const url = s.image || s.thumb
    if (onInsert && url) { onInsert(s, url); return }
    try {
      await navigator.clipboard.writeText(s.prompt)
      setCopied(s.id)
      setTimeout(() => setCopied(''), 1500)
    } catch { /* ignore */ }
  }

  const copyPrompt = async (s: StyleItem) => {
    try {
      await navigator.clipboard.writeText(s.prompt)
      setCopied(s.id)
      setTimeout(() => setCopied(''), 1500)
    } catch { /* ignore */ }
  }

  const fmtHeat = (n: number) => (n >= 10000 ? `${(n / 10000).toFixed(1)}w` : n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n || 0))

  return (
    <aside className="relative flex h-full w-[min(1080px,calc(100vw-48px))] flex-col overflow-hidden rounded-2xl border border-[var(--c-border-strong)] bg-[var(--c-app)] shadow-[var(--sh-panel)]">

      {/* ① 顶部：Tab + 搜索 + 图标 */}
      <div className="flex items-center gap-3 border-b border-[var(--c-border)] px-4 py-2.5">
        <div className="flex items-center gap-1">
          {TABS.map(([k, label]) => (
            <button key={k} onClick={() => setTab(k)}
                    className={`rounded-lg px-3 py-1.5 text-[13px] transition ${
                      tab === k ? 'bg-[var(--c-surface-2)] font-medium text-[var(--c-fg)]' : 'text-[var(--c-fg-4)] hover:text-[var(--c-fg-2)]'
                    }`}>{label}</button>
          ))}
        </div>

        <div className="mx-auto flex w-[320px] items-center gap-2 rounded-full border border-[var(--c-border)] bg-[var(--c-surface)] px-3 py-1.5">
          <input value={q} onChange={(e) => setQ(e.target.value)}
                 placeholder="搜索风格名称、作者"
                 className="min-w-0 flex-1 bg-transparent text-[12.5px] text-[var(--c-fg)] outline-none placeholder:text-[var(--c-fg-5)]" />
          <Search size={13} className="shrink-0 text-[var(--c-fg-5)]" />
        </div>

        <button className="node-toolbar-btn" title="在画廊中打开"
                onClick={() => window.open('https://malongan.github.io/style-source/gallery.html', '_blank')}>
          <ExternalLink size={14} />
        </button>
        <button className="node-toolbar-btn" title="关闭" onClick={onClose}><X size={15} /></button>
      </div>

      {/* ①b 板块切换：风格 / 姿态图鉴 / 衣装图鉴 */}
      <div className="flex items-center gap-1 border-b border-[var(--c-border)] px-4 py-1.5">
        {([
          ['style', '风格'],
          ['poses', '姿态图鉴'],
          ['costumes', '衣装图鉴'],
        ] as const).map(([k, label]) => (
          <button key={k} onClick={() => setBoard(k)}
                  className={`rounded-lg px-2.5 py-1 text-[12.5px] transition ${
                    board === k
                      ? 'bg-[var(--c-info-bg)] font-medium text-[var(--c-accent-text)]'
                      : 'text-[var(--c-fg-4)] hover:bg-[var(--c-hover)] hover:text-[var(--c-fg-2)]'
                  }`}>{label}</button>
        ))}
      </div>

      {/* ② 分类行 + 右侧筛选（仅「风格」板块） */}
      {board === 'style' && (<>
      <div className="flex items-center gap-2 border-b border-[var(--c-border)] px-4 py-2">
        <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
          {categories.map((c) => (
            <button key={c} onClick={() => { setTab('square'); setCat(c) }}
                    className={`shrink-0 rounded-full px-2.5 py-1 text-[12px] transition ${
                      tab === 'square' && cat === c
                        ? 'bg-[var(--c-info-bg)] font-medium text-[var(--c-accent-text)]'
                        : 'text-[var(--c-fg-4)] hover:bg-[var(--c-hover)] hover:text-[var(--c-fg-2)]'
                    }`}>{c}</button>
          ))}
        </div>
        <button onClick={() => setOnlyUsable(!onlyUsable)}
                className={`shrink-0 rounded-lg border px-2 py-1 text-[11.5px] transition ${
                  onlyUsable ? 'border-[var(--c-accent)] bg-[var(--c-info-bg)] text-[var(--c-accent-text)]'
                             : 'border-[var(--c-border)] text-[var(--c-fg-4)] hover:text-[var(--c-fg-2)]'
                }`}>
          {onlyUsable ? '✓ 仅看可用' : '仅看可用'}
        </button>
        <span className="shrink-0 rounded-lg bg-[var(--c-surface-2)] px-2 py-1 text-[11.5px] text-[var(--c-fg-3)]">
          全部 · {list.length}
        </span>
      </div>

      {/* ③ 卡片网格 */}
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
        {loading && (
          <div className="flex items-center justify-center py-20 text-[12.5px] text-[var(--c-fg-5)]">
            <Loader2 size={15} className="mr-2 animate-spin" />正在加载风格库…
          </div>
        )}
        {!loading && err && (
          <div className="mx-auto max-w-[460px] rounded-xl bg-[var(--c-warn-bg)] px-3 py-2 text-[12px] leading-5 text-[var(--c-warn)]">
            风格库拉取失败：{err}
            <div className="mt-1 text-[11px] opacity-80">
              后端需要能访问 malongan.github.io；首次拉取成功后会自动缓存到本地。
            </div>
          </div>
        )}
        {!loading && !err && !list.length && (
          <div className="py-20 text-center text-[12.5px] text-[var(--c-fg-5)]">
            {tab === 'fav' ? '还没有收藏任何风格' : tab === 'recent' ? '还没有使用记录' : '没有匹配的风格'}
          </div>
        )}

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6">
          {list.map((s) => (
            <div key={s.id} className="group">
              <button onClick={() => use(s)} title="点击用于画布"
                      className="relative block w-full overflow-hidden rounded-xl border border-[var(--c-border)] bg-[var(--c-surface-2)] transition hover:border-[var(--c-accent)]">
                <div className="aspect-[3/4] w-full">
                  <img src={s.thumb} alt={s.name} loading="lazy"
                       className="h-full w-full object-cover transition group-hover:scale-[1.03]"
                       onError={(e) => { (e.currentTarget as HTMLImageElement).style.visibility = 'hidden' }} />
                </div>
                {!s.thumb && (
                  <div className="absolute inset-0 flex items-center justify-center text-[var(--c-fg-5)]">
                    <Palette size={20} />
                  </div>
                )}
                {s.prompt
                  ? <span className="absolute left-1.5 top-1.5 rounded bg-black/55 px-1.5 py-0.5 text-[10px] text-white/95">可用</span>
                  : <span className="absolute left-1.5 top-1.5 rounded bg-black/45 px-1.5 py-0.5 text-[10px] text-white/70">仅展示</span>}

                {/* 商用标识（用户 2026-10-18）：只给声明了许可证的风格显示。
                    没有 license 的不标 —— 宁可少标，也不能让用户误以为可以随便商用。 */}
                {s.commercial && (
                  <span title={s.license ? `许可：${s.license}` : '可商用'}
                        className="absolute right-1.5 top-1.5 rounded bg-emerald-500/85 px-1.5 py-0.5 text-[10px] font-medium text-white">
                    商用
                  </span>
                )}

                {copied === s.id && (
                  <div className="absolute inset-0 flex items-center justify-center bg-black/55 text-[12px] font-medium text-white">提示词已复制 ✓</div>
                )}
                <div className="absolute inset-x-0 bottom-0 flex items-center gap-1 bg-gradient-to-t from-black/70 to-transparent px-1.5 pb-1 pt-5 opacity-0 transition group-hover:opacity-100">
                  <span className="flex-1 truncate text-[10px] text-white/95">点击用于画布</span>
                  <button onClick={(e) => { e.stopPropagation(); toggleFav(s.id) }}
                          className="rounded p-0.5 text-white/95 hover:text-rose-300" title="收藏">
                    <Heart size={12} fill={favs.includes(s.id) ? 'currentColor' : 'none'} />
                  </button>
                  <button onClick={(e) => { e.stopPropagation(); setDetail(s) }}
                          className="rounded p-0.5 text-white/95 hover:text-white" title="放大查看">
                    <Maximize2 size={12} />
                  </button>
                </div>
              </button>

              {/* 卡片下方：名称 + 作者·热度（对齐截图） */}
              <div className="mt-1.5 px-0.5">
                <div className="flex items-center gap-1">
                  <span className="truncate text-[12px] text-[var(--c-fg)]">{s.name}</span>
                  {favs.includes(s.id) && <Star size={10} className="shrink-0 text-amber-400" fill="currentColor" />}
                </div>
                {/* 中文名副标题（可选字段）。
                    ⚠️ 主名保持英文 —— 那是喂给生图模型的提示词骨架，中文只做检索参考。 */}
                {s.nameCn && (
                  <div className="truncate text-[10.5px] text-[var(--c-fg-4)]">{s.nameCn}</div>
                )}
                <div className="flex items-center gap-1 text-[10.5px] text-[var(--c-fg-5)]">
                  <span className="truncate">{s.author || '—'}</span>
                  {s.commercial && (
                    <span className="shrink-0 rounded bg-emerald-500/15 px-1 text-[9px] text-emerald-500">商用</span>
                  )}
                  <span className="ml-auto flex shrink-0 items-center gap-0.5">
                    <Heart size={9} />{fmtHeat(s.heat)}
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      </>)}

      {/* ③b 参考图鉴（姿态 / 衣装）：点卡片直接插入画布 */}
      {board !== 'style' && (
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
          <RefAtlasBoard kind={board} onInsert={onInsert} />
        </div>
      )}

      {/* ④ 详情弹窗 */}
      {detail && (
        <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/55 p-6" onClick={() => setDetail(null)}>
          <div className="max-h-[88vh] w-[720px] max-w-full overflow-hidden rounded-2xl border border-[var(--c-border-strong)] bg-[var(--c-app)] shadow-2xl"
               onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center gap-2 border-b border-[var(--c-border)] px-4 py-3">
              <Palette size={15} className="text-[var(--c-accent)]" />
              <span className="text-[13px] font-medium">{detail.name}</span>
              <span className="rounded bg-[var(--c-surface-2)] px-1.5 py-0.5 text-[10.5px] text-[var(--c-fg-4)]">{detail.category}</span>
              {detail.ratio && <span className="text-[10.5px] text-[var(--c-fg-5)]">{detail.ratio}</span>}
              <button onClick={() => toggleFav(detail.id)} className="ml-auto hover:text-rose-400" title="收藏">
                <Heart size={14} fill={favs.includes(detail.id) ? 'currentColor' : 'none'} />
              </button>
              <button className="node-toolbar-btn" onClick={() => setDetail(null)}><X size={14} /></button>
            </div>
            <div className="max-h-[62vh] overflow-y-auto p-4">
              <div className="flex gap-4">
                <img src={detail.image || detail.thumb} alt={detail.name}
                     className="w-[220px] shrink-0 rounded-xl border border-[var(--c-border)] object-cover" />
                <div className="min-w-0 flex-1">
                  {detail.summary && <p className="text-[12.5px] leading-5 text-[var(--c-fg-2)]">{detail.summary}</p>}
                  {!!detail.tags.length && (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {detail.tags.map((t) => (
                        <span key={t} className="rounded-full bg-[var(--c-surface-2)] px-2 py-0.5 text-[10.5px] text-[var(--c-fg-4)]">{t}</span>
                      ))}
                    </div>
                  )}
                  <div className="mt-2 text-[11px] text-[var(--c-fg-5)]">
                    {detail.nameCn && <span className="mr-1 text-[var(--c-fg-4)]">{detail.nameCn} · </span>}
                    作者：{detail.author || '—'} · 热度 {fmtHeat(detail.heat)}{detail.code ? ` · ${detail.code}` : ''}
                  </div>
                  {/* 许可与来源（用户 2026-10-18）：商用与否要能让创作者查证 */}
                  {(detail.license || detail.source) && (
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[10.5px]">
                      {detail.commercial && (
                        <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-emerald-500">✓ 可商用</span>
                      )}
                      {detail.license && (
                        <span className="text-[var(--c-fg-5)]">许可：{detail.license}</span>
                      )}
                      {detail.source && (
                        <span className="text-[var(--c-fg-5)]">来源：{detail.source}</span>
                      )}
                    </div>
                  )}
                </div>
              </div>
              <div className="mt-3">
                <div className="mb-1.5 text-[11.5px] text-[var(--c-fg-4)]">风格提示词</div>
                <div className="max-h-56 overflow-y-auto whitespace-pre-wrap break-words rounded-lg bg-[var(--c-surface-2)] px-3 py-2 text-[12px] leading-5 text-[var(--c-fg-2)]">
                  {detail.prompt || '（该风格没有提供提示词文本）'}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-2 border-t border-[var(--c-border)] px-4 py-3">
              <button className="btn btn-primary" onClick={() => copyPrompt(detail)}>
                {copied === detail.id ? <><Check size={13} />已复制</> : '复制提示词'}
              </button>
              {onInsert && detail.image && (
                <button className="btn" onClick={() => { onInsert(detail, detail.image || detail.thumb); setDetail(null) }}>
                  插入画布
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </aside>
  )
}
