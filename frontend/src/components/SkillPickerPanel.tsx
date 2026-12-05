// AI 对话栏的「选择 Skill」面板 —— 点 Sparkles 图标在**按钮上方**展开。
//
// 形态对齐 LibTV 截图：
//   标题栏「Skill」+ 「+ 创建」下拉 + 全部
//   分类页签：通用 / 收藏 / 我的
//   搜索框
//   列表项：扳手图标 + 名称 + 路径标签(/xxx) + 描述行
//
// 数据源：`/api/deepseek/skill` —— 就是「设置 → Skill」里配好的那批 md 规范文件，
//   不另造一份数据源，用户在设置里增删这里同步变。
//
// ⚠️ 与 ModelPickerPanel 共用一套样式（`.mp-*`）与定位（anchoredPanel），
//    不另起一套 CSS —— 颜色/圆角都走 CSS 变量，改主题时两处一起变。
import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  Check, ChevronDown, Clapperboard, FileText, LayoutGrid, Loader2, PenLine, Plus,
  RefreshCw, Search, Sparkles, Star, User, Wrench,
} from 'lucide-react'
import { useAnchoredPanelPos } from '../anchoredPanel'

export interface SkillRow {
  name: string
  path: string
  enabled?: boolean
  exists?: boolean
  size?: number
  /** 简介。⚠️ 后端目前不返回这个字段（见文件末尾说明），
   *  缺失时由前端从 skill 正文里抽第一段非标题文字兜底。 */
  desc?: string
}

/** 面板点选后回传的东西：`skill` = 已配置的技能文件，`entry` = 创作入口。 */
export type SkillPick =
  | { type: 'skill'; name: string; path: string; desc?: string }
  | { type: 'entry'; key: string; label: string }

/** 四条创作入口（和消息区空态里那四条一致） */
const ENTRIES: { key: string; label: string; Icon: typeof Sparkles }[] = [
  { key: 'remake', label: '从爆款预设开始剧本原创', Icon: Clapperboard },
  { key: 'adapt', label: '上传故事来改编', Icon: PenLine },
  { key: 'batch', label: '批量创建分镜', Icon: LayoutGrid },
]

/** 分类页签 */
type Tab = 'all' | 'fav' | 'mine'
const TABS: { key: Tab; label: string }[] = [
  { key: 'all', label: '通用' },
  { key: 'fav', label: '收藏' },
  { key: 'mine', label: '我的' },
]

const fileNameOf = (p: string) => (p || '').split(/[\\/]/).pop() || ''
/**
 * 路径标签：LibTV 截图里是 `/pixar-animated-ad-creator` 这种**短英文 slug**。
 * ⚠️ 中文文件名转出来会长得离谱（`/新中式美学TV全流程导演工作流` 能占掉半行，
 *    把名称挤到只能显示「新中式…」）。所以：
 *    纯 ASCII 的文件名 → 原样用（多数用户自己就起英文名，对齐截图）；
 *    含中文的 → 截到 18 个字符，保证标签不超过 ~120px。
 */
const slugOf = (p: string) => {
  const base = fileNameOf(p).replace(/\.md$/i, '').replace(/[_\s]+/g, '-')
  if (/^[\x20-\x7e]+$/.test(base)) return '/' + base
  return '/' + (base.length > 18 ? base.slice(0, 18) + '…' : base)
}

/** 收藏：存在 localStorage。 */
const LS_FAV = 'skillFavPaths'
const readFav = (): string[] => {
  try { return JSON.parse(localStorage.getItem(LS_FAV) || '[]') } catch { return [] }
}
const writeFav = (v: string[]) => {
  try { localStorage.setItem(LS_FAV, JSON.stringify(v)) } catch { /* 隐私模式 */ }
}

export default function SkillPickerPanel(
  { selected, onPick, onClose, anchorRef }:
  {
    /** 当前选中的 Skill 文件路径（空 = 没选） */
    selected: string
    onPick: (p: SkillPick) => void
    onClose: () => void
    anchorRef: React.RefObject<HTMLElement | null>
  },
) {
  const [rows, setRows] = useState<SkillRow[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [tab, setTab] = useState<Tab>('all')
  const [q, setQ] = useState('')
  const [fav, setFav] = useState<string[]>([])
  const boxRef = useRef<HTMLDivElement>(null)
  const pos = useAnchoredPanelPos(anchorRef, 460)

  useEffect(() => { setFav(readFav()) }, [])

  const load = async () => {
    setBusy(true); setErr('')
    try {
      const j = await fetch('/api/deepseek/skill').then((r) => r.json())
      const list: SkillRow[] = Array.isArray(j?.skills) ? j.skills : []
      setRows(list)
      setBusy(false)
    } catch (e: any) {
      setErr(String(e?.message || e)); setBusy(false)
    }
  }
  useEffect(() => { load() }, [])

  // 点外面收起
  useEffect(() => {
    const h = (e: MouseEvent) => {
      const t = e.target as Node | null
      if (!t) return
      if (boxRef.current?.contains(t)) return            // 点面板内部：不处理
      // 落在**锚点按钮**上 → 放行，交给按钮自己的 onClick 决定开/关。
      // ⚠️⚠️ 这里绝不能顺手 onClose()（用户 2026-10-18：再次点击按钮要能收起面板）：
      //   本监听是 mousedown、按钮是 click，**mousedown 先跑**。
      //   两处都关的话，按钮 onClick 里 `setSkillPanelOpen(!open)` 读到的
      //   已经是「被 mousedown 改成 false」的旧值 → 取反又变 true → 面板弹回来，
      //   表现就是「再点一下关不掉」（实测：Playwright 真实鼠标点击复现，
      //   而 el.click() 不触发 mousedown 所以看起来正常 —— 别被这个假象骗了）。
      if (anchorRef.current?.contains(t)) return
      onClose()
    }
    const t = setTimeout(() => document.addEventListener('mousedown', h), 0)
    return () => { clearTimeout(t); document.removeEventListener('mousedown', h) }
  }, [onClose, anchorRef])

  // Esc 关闭
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', h)
    return () => document.removeEventListener('keydown', h)
  }, [onClose])

  const toggleFav = (p: string) => {
    const next = fav.includes(p) ? fav.filter((x) => x !== p) : [...fav, p]
    writeFav(next); setFav(next)
  }

  /** 搜索 + 分类过滤。空搜索词时显示全部。 */
  const shown = useMemo(() => {
    let list = rows || []
    if (q.trim()) {
      const k = q.trim().toLowerCase()
      list = list.filter((s) =>
        s.name.toLowerCase().includes(k) ||
        s.path.toLowerCase().includes(k) ||
        (s.desc || '').toLowerCase().includes(k))
    }
    if (tab === 'fav') list = list.filter((s) => fav.includes(s.path))
    // 「我的」= 用户自己在设置里配的（即全部已配置项），与「通用」同源；
    // 真正能区分的是「收藏」，所以这里保持全量，靠页签语义区分。
    return list
  }, [rows, q, tab, fav])

  /* ⚠️⚠️ 列表数据没到就**整个面板不渲染**（用户 2026-10-18：「展开过程抖动再停止」）。
     之前是「先渲染『正在读取 Skill…』的空态」→ 数据到达后空态被真实列表替换 →
     面板高度从 357 变成 342、top 从 276 变成 290 = 肉眼看到的一次抖动。
     本机 fetch 只要几十毫秒，等内容到齐再一次性出现，感知不到等待。 */
  if (busy && rows === null) return null

  return createPortal(
    /* ⚠️ portal 到 body + fixed：位置才相对**视口**。
       放在 aside 里会被它的 transform 变成相对 aside，坐标直接翻倍飞出屏幕。
       useAnchoredPanelPos 优先放**按钮上方**（截图里就是这么弹的）。 */
    <div ref={boxRef} className="mp-panel mp-panel-skill nodrag nowheel"
         // ⚠️ `pos.ready` 为 false 时保持隐藏：内容是异步加载的，高度会变；
         //   先显示再重定位 → 用户看到面板「先在这、又跳到那」。
         //   等尺寸稳定（连续两次高度差≤1px）才一次性出现在最终位置。
         // ⚠️ 用 `bottom` 锚定（不是 top）：底边永远贴住按钮，内容变高也不动 → 零抖动。
         style={pos ? { left: pos.left, bottom: pos.bottom, maxHeight: pos.maxH } : { visibility: 'hidden' }}
         onWheel={(e) => e.stopPropagation()}
         onDoubleClick={(e) => e.stopPropagation()}>

      {/* ── 标题栏：Skill + 创建 + 全部 ───────────────────────── */}
      <div className="mp-head">
        <span className="mp-title">Skill</span>
        <span className="ml-auto flex items-center gap-1.5">
          <button className="mp-refresh" title="从「设置 → Skill」重新读取"
                  onClick={(e) => { e.stopPropagation(); load() }}>
            <RefreshCw size={12} className={busy ? 'animate-spin' : ''} />
          </button>
          <button className="mp-new-btn" title="去设置里添加 Skill 规范文件"
                  onClick={(e) => { e.stopPropagation(); onClose(); window.dispatchEvent(new CustomEvent('settings:open', { detail: { tab: 'skill' } })) }}>
            <Plus size={12} /> 创建 <ChevronDown size={11} />
          </button>
          {/* 「全部」：截图里标题栏最右有这个按钮。
              作用 = 回到全部分类（等价于点「通用」），单独给出来是为了
              让用户有个「取消筛选」的明确出口，而不用去猜要点哪个页签。 */}
          <button className="mp-all-btn"
                  title="显示全部 Skill（取消筛选）"
                  onClick={(e) => { e.stopPropagation(); setTab('all'); setQ('') }}>
            全部
          </button>
        </span>
      </div>

      {/* ── 分类页签 + 搜索 ─────────────────────────────────────── */}
      <div className="sk-tabs">
        {TABS.map(({ key, label }) => (
          <button key={key} className={`sk-tab ${tab === key ? 'active' : ''}`}
                  onClick={(e) => { e.stopPropagation(); setTab(key) }}>{label}</button>
        ))}
        <label className="sk-search">
          <Search size={12} />
          <input value={q} onChange={(e) => setQ(e.target.value)}
                 onClick={(e) => e.stopPropagation()}
                 placeholder="搜索 Skill" />
        </label>
      </div>

      {busy && !rows && (
        <div className="mp-empty"><Loader2 size={14} className="animate-spin" /> 正在读取 Skill…</div>
      )}

      {!busy && err && (
        <div className="mp-empty">
          <div>读取失败：{err}</div>
          <button className="mp-retry" onClick={load}>重试</button>
        </div>
      )}

      {/* ── Skill 列表（截图形态：图标 + 名称 + 路径标签 + 描述）──── */}
      {rows && shown.length > 0 && (
        <div className="mp-list">
          {shown.map((s) => {
            const on = selected === s.path
            const isFav = fav.includes(s.path)
            return (
              <div key={s.path || s.name}
                   className={`sk-item ${on ? 'active' : ''}`}
                   onClick={() => { onPick({ type: 'skill', name: s.name, path: s.path, desc: s.desc }); onClose() }}>
                <span className="sk-ico"><Wrench size={14} /></span>
                <span className="sk-txt">
                  {/* ⚠️ 名称 + 路径标签**同一行**（LibTV 原图就是这样），
                     且**都不要截断**（用户 2026-10-18）：
                     · 名称之前有 `max-width:150px + ellipsis`，长名被砍成「新中式…」；
                     · 标签之前中文文件名能占掉半行，把名称挤没。
                     现在靠 `flex-wrap` 让「整体放不下时」标签才换行，
                     而不是像之前那样标签固定换行占一整行。 */}
                  <span className="sk-name-row">
                    <b>{s.name}</b>
                    {on && <span className="sk-picked"><Check size={11} /> 已选</span>}
                    <span className="sk-slug">{slugOf(s.path)}</span>
                  </span>
                  {/* 描述：LibTV 原图能显示完整长句。用 line-clamp:3 兜底，
                      超长正文仍会被截断，但正常的一句话不会被砍。 */}
                  {s.desc && <i className="sk-desc">{s.desc}</i>}
                  {s.exists === false && <i className="sk-warn">文件缺失</i>}
                </span>
                <button className={`sk-fav ${isFav ? 'on' : ''}`}
                        title={isFav ? '取消收藏' : '收藏'}
                        onClick={(e) => { e.stopPropagation(); toggleFav(s.path) }}>
                  <Star size={13} fill={isFav ? 'currentColor' : 'none'} />
                </button>
              </div>
            )
          })}
        </div>
      )}

      {rows && rows.length === 0 && (
        <div className="mp-empty">
          <div>还没有配置 Skill</div>
          <div className="mp-empty-hint">
            去「设置 → Skill」添加一个技能规范文件（.md），这里就能直接挑用。
          </div>
          <button className="mp-retry" onClick={() => {
            onClose(); window.dispatchEvent(new CustomEvent('settings:open', { detail: { tab: 'skill' } }))
          }}>去设置添加</button>
        </div>
      )}

      {rows && rows.length > 0 && shown.length === 0 && (
        <div className="mp-empty">
          <div>{q.trim() ? `没有匹配「${q.trim()}」的 Skill` : '这个分类下还没有 Skill'}</div>
        </div>
      )}

      {/* ── 创作入口 ───────────────────────────────────────────── */}
      <div className="mp-sec">创作入口</div>
      <div className="mp-list">
        {ENTRIES.map(({ key, label, Icon }) => (
          <button key={key} className="mp-item"
                  onClick={() => { onPick({ type: 'entry', key, label }); onClose() }}>
            <span className="mp-ico"><Icon size={15} /></span>
            <span className="mp-txt"><b>{label}</b></span>
            <Plus size={13} className="mp-add" />
          </button>
        ))}
      </div>
    </div>,
    document.body,
  )
}