// Dock 面板集合：快捷键（可自定义）/ 角色库 / 生成历史 / 使用说明
// 视觉按用户 2026-10-21 给的 LibTV 参考图 1:1 还原。
import { useEffect, useState, type ReactNode } from 'react'
import {
  X, Search, Plus, Keyboard, History as HistoryIcon, BookOpen,
  Smile, MousePointer2, Hand, Grid3x3, ListFilter, LayoutGrid, Rows3,
  ChevronDown, ChevronRight,
} from 'lucide-react'
import { api, fileRaw } from '../api'

/* ══════════════════════ 快捷键（可自定义） ══════════════════════ */

export type ShortcutGroup = '创作' | '缩放' | '移动画布' | '其他'

export interface ShortcutItem {
  id: string
  group: ShortcutGroup
  label: string
  keys: string[]          // 例如 ['Ctrl', 'Z']
  /** 这个键位绑定的动作。⚠️ 有 action 才会被 `Editor` 的 keydown 分发执行；
   *  没有 action 的项只会在面板里"展示"，按了不动（这正是 2026-10-25 之前的坑）。 */
  action?: ShortcutAction
}

export type ShortcutAction =
  | 'undo' | 'redo' | 'fit'
  | 'zoomIn' | 'zoomOut'
  | 'group' | 'ungroup' | 'link' | 'copyNode'
  | 'newNode' | 'tidy'
  | 'move' | 'hand'
  | 'search' | 'delete' | 'generate'

export const DEFAULT_SHORTCUTS: ShortcutItem[] = [
  // 创作
  { id: 'group', group: '创作', label: '成组', keys: ['Ctrl', 'G'], action: 'group' },
  { id: 'ungroup', group: '创作', label: '解组', keys: ['Ctrl', 'Shift', 'G'], action: 'ungroup' },
  { id: 'link', group: '创作', label: '连线', keys: ['Ctrl', 'L'], action: 'link' },
  { id: 'copyNode', group: '创作', label: '复制节点和连线', keys: ['Ctrl', 'D'], action: 'copyNode' },
  { id: 'generate', group: '创作', label: '生成', keys: ['Ctrl', 'Enter'], action: 'generate' },
  { id: 'newNode', group: '创作', label: '新建节点', keys: ['Tab'], action: 'newNode' },
  // 缩放
  { id: 'zoomIn', group: '缩放', label: '放大', keys: ['Ctrl', '+'], action: 'zoomIn' },
  { id: 'zoomOut', group: '缩放', label: '缩小', keys: ['Ctrl', '-'], action: 'zoomOut' },
  { id: 'fit', group: '缩放', label: '适应画布', keys: ['Ctrl', '0'], action: 'fit' },
  // 移动画布
  { id: 'move', group: '移动画布', label: '移动', keys: ['V'], action: 'move' },
  { id: 'hand', group: '移动画布', label: '抓手工具', keys: ['H'], action: 'hand' },
  { id: 'tidy', group: '移动画布', label: '整理画布', keys: ['Alt', 'Shift', 'F'], action: 'tidy' },
  // 其他
  { id: 'undo', group: '其他', label: '撤销', keys: ['Ctrl', 'Z'], action: 'undo' },
  { id: 'redo', group: '其他', label: '重做', keys: ['Ctrl', 'Shift', 'Z'], action: 'redo' },
  /* ⚠️ 名字按**实际行为**来：Ctrl+F 打开的是「添加节点」面板里的**节点类型**搜索，
     不是搜画布上已有的节点（2026-10-25 QA 修正，别再叫「画布节点搜索」误导用户） */
  { id: 'search', group: '其他', label: '搜索节点类型', keys: ['Ctrl', 'F'], action: 'search' },
  { id: 'remove', group: '其他', label: '删除', keys: ['Del'], action: 'delete' },
]

const SC_KEY = 'ic-shortcuts'

/** 读取用户自定义后的快捷键（未改过的用默认值） */
export function loadShortcuts(): ShortcutItem[] {
  try {
    const raw = localStorage.getItem(SC_KEY)
    if (!raw) return DEFAULT_SHORTCUTS
    const custom = JSON.parse(raw) as Record<string, string[]>
    return DEFAULT_SHORTCUTS.map((s) =>
      custom[s.id] ? { ...s, keys: custom[s.id] } : s)
  } catch {
    return DEFAULT_SHORTCUTS
  }
}

export function saveShortcut(id: string, keys: string[]) {
  try {
    const raw = localStorage.getItem(SC_KEY)
    const custom = raw ? (JSON.parse(raw) as Record<string, string[]>) : {}
    custom[id] = keys
    localStorage.setItem(SC_KEY, JSON.stringify(custom))
  } catch { /* ignore */ }
}

/** 把 {id: keys} 变成 触发器：按下的键组合是否命中 */
export function matchShortcut(
  items: ShortcutItem[], action: ShortcutItem['action'], e: KeyboardEvent,
): boolean {
  if (!action) return false
  const hit = items.find((s) => s.action === action)
  if (!hit) return false
  const want = hit.keys.map((k) => k.toLowerCase())
  const got: string[] = []
  if (e.ctrlKey || e.metaKey) got.push('ctrl')
  if (e.altKey) got.push('alt')
  if (e.shiftKey) got.push('shift')
  const k0 = e.key.toLowerCase()
  /* ⚠️⚠️ **'+' 要归一化**（用户 2026-10-25 QA：Ctrl+加号放大按不出来）：
     绝大多数键盘上 '+' 得按 Shift+=，于是事件是 `['ctrl','shift','=']`，
     而面板写的是 `['Ctrl','+']` → 长度和内容都对不上，永远命中不了。
     这里只要"想要的是加号、按下的也是 + 或 =" 就直接判 ctrl/alt 是否吻合。 */
  const wantPlus = want.includes('+') || want.includes('=')
  if (wantPlus && (k0 === '+' || k0 === '=')) {
    return ((e.ctrlKey || e.metaKey) === want.includes('ctrl')) && (e.altKey === want.includes('alt'))
  }
  const k = k0
  if (!['control', 'meta', 'alt', 'shift'].includes(k)) got.push(k === ' ' ? 'space' : k)
  if (got.length !== want.length) return false
  return want.every((w) => got.includes(w))
}

/* ⚠️ 2026-10-21 用户给了 LibTV 的快捷键面板参考图：
   键位是**浅灰底 + 深色字**的小方块（很浅的描边几乎看不见），
   而我们做的是「深底 + 浅字 + 明显描边」，整张面板的调子完全不一样。
   ✅ 这里改成浅灰键帽；深色主题下也是浅灰（和 LibTV 一致）。

   ⚠️⚠️ **键帽尺寸是被截图纠正过的**：我一度放大到 min-w 26 / px-2 / 12px，
      结果文字全被截断（「合并并重组」→「合...」「复制节点和连线」→「复制作节...」）。
      算过账：LibTV 每列约 202px，而最长组合 `Ctrl+Alt+Shift+G` 四个键帽
      就要 ~130px，留给文字只剩 3~4 个字 —— 参考图里那几行本来也是紧贴的。
      ✅ 所以键帽回到接近 LibTV 的比例（min-w 22 / px-1.5 / 11px），
         面板再**加宽到 960px**（每列 ~240px）把空间让给文字。 */
function KeyCap({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex min-w-[22px] items-center justify-center rounded-[5px]
                     bg-[#d6d6d6] px-1.5 py-[2px] text-[11px] font-medium text-[#1c1c1c]">
      {children}
    </span>
  )
}

/** 快捷键**列表体**（分组 + 可改键 + 搜索）——外壳由调用方决定。
 *  · inline=false →居中大弹窗（旧行为，保留备用）
 *  · inline=true  → 贴着 dock 向上展开的面板（用户 2026-10-21 定稿：
 *      「应该直接展开，而不是多出来一个按钮」）
 *  两边共用同一份逻辑，改键/搜索行为完全一致。 */
function ShortcutsBody({ items, editing, setEditing, q, setQ }: {
  items: ShortcutItem[]
  editing: string
  setEditing: (v: string) => void
  q: string
  setQ: (v: string) => void
}) {
  const groups: ShortcutGroup[] = ['创作', '缩放', '移动画布', '其他']
  const shown = items.filter((s) =>
    !q || s.label.includes(q) || s.keys.join('+').toLowerCase().includes(q.toLowerCase()))
  return (
    <>
      {/* ⚠️ 搜索框已上移到 ShortcutsDockPanel 的头部行、和 ✕ **同一行**
          （用户 2026-11-07：「搜索快捷键跟关闭对齐，下方的内容整体向上调整一些」）。
          原来这里是独立的一行 → 顶上有两行空空的地方，内容整体偏低。
          现在直接从分组网格开始，grid 的 pt 也调小了，内容整体上移。 */}
      <div className="grid grid-cols-4 gap-0 px-2 pb-4 pt-0">
        {groups.map((g) => (
          <div key={g} className="border-r border-[var(--c-border-2)] px-4 py-2 last:border-r-0">
            <div className="mb-2.5 text-[12.5px] font-medium text-[var(--c-accent-text)]">{g}</div>
            <div className="space-y-2.5">
              {shown.filter((s) => s.group === g).map((s) => (
                <button key={s.id}
                        onClick={() => setEditing(s.id)}
                        className="flex w-full items-center gap-2 text-left">
                  <span className="min-w-0 flex-1 truncate text-[12px] text-[var(--c-fg-2)]">{s.label}</span>
                  {editing === s.id ? (
                    <span className="rounded-md border border-[var(--c-accent)] px-1.5 py-0.5
                                     text-[11px] text-[var(--c-accent)]">按下新按键…</span>
                  ) : (
                    <span className="flex shrink-0 items-center gap-1">
                      {s.keys.map((k, i) => (
                        <span key={i} className="flex items-center gap-1">
                          {i > 0 && <span className="text-[10px] text-[var(--c-fg-5)]">+</span>}
                          <KeyCap>{k}</KeyCap>
                        </span>
                      ))}
                    </span>
                  )}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </>
  )
}

export function ShortcutsModal({ onClose }: { onClose: () => void }) {
  const [items, setItems] = useState<ShortcutItem[]>(loadShortcuts())
  const [editing, setEditing] = useState<string>('')
  const [q, setQ] = useState('')

  // 录制新按键
  useEffect(() => {
    if (!editing) return
    const onKey = (e: KeyboardEvent) => {
      e.preventDefault(); e.stopPropagation()
      if (e.key === 'Escape') { setEditing(''); return }
      const keys: string[] = []
      if (e.ctrlKey || e.metaKey) keys.push('Ctrl')
      if (e.altKey) keys.push('Alt')
      if (e.shiftKey) keys.push('Shift')
      const k = e.key
      if (!['Control', 'Meta', 'Alt', 'Shift'].includes(k)) {
        keys.push(k === ' ' ? 'Space' : (k.length === 1 ? k.toUpperCase() : k))
      }
      if (!keys.length) return
      setItems((prev) => prev.map((s) => (s.id === editing ? { ...s, keys } : s)))
      saveShortcut(editing, keys)
      setEditing('')
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [editing])

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/55 p-6"
         onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className="nodrag w-full max-w-[1080px] rounded-2xl border border-[var(--c-border)]
                      bg-[var(--c-surface)] shadow-2xl">
        <div className="flex items-center justify-end px-5 pt-3">
          <button onClick={onClose} className="rounded-lg p-1 text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]">
            <X size={15} />
          </button>
        </div>
        <ShortcutsBody items={items} editing={editing} setEditing={setEditing} q={q} setQ={setQ} />
      </div>
    </div>
  )
}


/** dock 栏「快捷键」用的展开面板（用户 2026-10-21）。
 *  点键盘图标 → **直接**把列表贴着 dock 展开，没有中间那层菜单。
 *  观感与素材库 / 操作方式那几个下拉一致：圆角面板 + 尖角指向图标
 *  （⚠️ 尖角由外层 `PanelBox` 统一画 —— 用户 2026-10-22 把 dock 改成可放四边，
 *   弹层方向变了、尖角也得跟着换位置，这里就不能再自己画一个）。 */
export function ShortcutsDockPanel({ onClose, style }: {
  onClose: () => void
  style?: React.CSSProperties
}) {
  const [items, setItems] = useState<ShortcutItem[]>(loadShortcuts())
  const [editing, setEditing] = useState('')
  const [q, setQ] = useState('')

  /* 改键：点某一行进入「按下新按键…」→ 监听下一次 keydown */
  useEffect(() => {
    if (!editing) return
    const onKey = (e: KeyboardEvent) => {
      e.preventDefault(); e.stopPropagation()
      const keys: string[] = []
      if (e.ctrlKey || e.metaKey) keys.push('Ctrl')
      if (e.altKey) keys.push('Alt')
      if (e.shiftKey) keys.push('Shift')
      const k = e.key
      if (!['Control', 'Meta', 'Alt', 'Shift'].includes(k)) {
        keys.push(k === ' ' ? 'Space' : (k.length === 1 ? k.toUpperCase() : k))
      }
      if (!keys.length) return
      setItems((prev) => prev.map((s) => (s.id === editing ? { ...s, keys } : s)))
      saveShortcut(editing, keys)
      setEditing('')
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [editing])

  return (
    <div className="nodrag rounded-2xl border border-[var(--c-border)]
                    bg-[var(--c-surface)] p-1.5 shadow-[var(--sh-panel)]"
         style={{ ...style, width: 'min(1200px, calc(100vw - 16px))' }}
         onMouseDown={(e) => e.stopPropagation()}>
      {/* 头部行：搜索框（右对齐）和关闭按钮**同一行**，垂直居中对齐 */}
      <div className="flex items-center gap-3 px-4 pb-1 pt-3">
        <div className="ml-auto flex w-[280px] max-w-[46vw] items-center gap-1.5 rounded-lg
                        border border-[var(--c-border)] bg-[var(--c-app)] px-2 py-1">
          <Search size={12} className="shrink-0 text-[var(--c-fg-5)]" />
          <input value={q} onChange={(e) => setQ(e.target.value)}
                 placeholder="搜索快捷键"
                 className="w-full bg-transparent text-[12px] text-[var(--c-fg)] outline-none" />
        </div>
        <button onClick={onClose}
                className="shrink-0 rounded-lg p-1.5 text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]">
          <X size={15} />
        </button>
      </div>
      <div className="max-h-[950px] overflow-y-auto nodrag nowheel">
        <ShortcutsBody items={items} editing={editing} setEditing={setEditing} q={q} setQ={setQ} />
      </div>
    </div>
  )
}

/* ══════════════════════ 角色库 ══════════════════════ */

interface RoleItem { id: string; name: string; from: 'mine' | 'official'; note?: string }

const OFFICIAL_ROLES: RoleItem[] = [
  { id: 'o1', name: '通用写实演员', from: 'official', note: '适用于多种实拍风格' },
  { id: 'o2', name: '国风古装', from: 'official', note: '水墨 / 写意国风' },
  { id: 'o3', name: '二次元少女', from: 'official', note: '动画质感' },
  { id: 'o4', name: '产品展示模特', from: 'official', note: '电商场景' },
]

const ROLE_KEY = 'ic-my-roles'

export function RoleLibraryModal({ onClose }: { onClose: () => void }) {
  const [tab, setTab] = useState<'mine' | 'official'>('mine')
  const [mine, setMine] = useState<RoleItem[]>(() => {
    try { return JSON.parse(localStorage.getItem(ROLE_KEY) || '[]') } catch { return [] }
  })
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('')
  const [filter, setFilter] = useState('全部')
  const [view, setView] = useState<'list' | 'split' | 'grid'>('grid')

  const list = tab === 'mine' ? mine : OFFICIAL_ROLES
  const filtered = filter === '全部' ? list : list.filter((r) => r.from === filter)

  const create = () => {
    const n = name.trim()
    if (!n) return
    const item: RoleItem = { id: `r${Date.now()}`, name: n, from: 'mine' }
    const next = [...mine, item]
    setMine(next)
    try { localStorage.setItem(ROLE_KEY, JSON.stringify(next)) } catch { /* ignore */ }
    setName(''); setCreating(false)
  }

  /* LibTV 的角色库是一个**几乎占满窗口**的大面板：
     顶部标题行 → 筛选行 → 横向角色轮播 → 底部操作条。
     我们之前做成了居中的小弹层，高度只有屏幕一半，比例完全不对。 */
  return (
    <div className="fixed inset-0 z-[70] flex items-start justify-center bg-black/55 p-6"
         onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      {/* ⚠️ 2026-10-21 用户：「角色库在当前效果下继续调整宽度更宽一些」→ 1200 → 1440px。 */}
      <div className="nodrag flex h-[calc(100vh-56px)] w-[min(1440px,96vw)] flex-col overflow-hidden
                      rounded-2xl border border-[var(--c-border)] bg-[var(--c-app)] shadow-2xl">
        {/* ① 标题行：两个 tab 是纯文字，✕ 在最右 */}
        <div className="flex items-center gap-4 px-7 pt-6">
          <button onClick={() => setTab('mine')}
                  className={`text-[15px] transition ${tab === 'mine' ? 'font-medium text-[var(--c-fg)]'
                                                                  : 'text-[var(--c-fg-4)] hover:text-[var(--c-fg-2)]'}`}>
            我的角色库
          </button>
          <button onClick={() => setTab('official')}
                  className={`text-[15px] transition ${tab === 'official' ? 'font-medium text-[var(--c-fg)]'
                                                                    : 'text-[var(--c-fg-4)] hover:text-[var(--c-fg-2)]'}`}>
            官方角色库
          </button>
          <button onClick={onClose} className="ml-auto rounded-lg p-1 text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]">
            <X size={17} />
          </button>
        </div>

        {/* ② 筛选行 + 右侧视图切换 */}
        <div className="mt-4 flex items-center gap-2 px-7">
          {['性别', '年龄段', '文化区域'].map((f) => (
            <button key={f} className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--c-border)]
                                         bg-[var(--c-surface)] px-2.5 py-1.5 text-[12px] text-[var(--c-fg-2)]
                                         transition hover:border-[var(--c-border-strong)]">
              {f}
              <ChevronDown size={12} className="opacity-60" />
            </button>
          ))}
          <button className="rounded-lg border border-[var(--c-border)] bg-[var(--c-surface)] p-2
                             text-[var(--c-fg-3)] transition hover:border-[var(--c-border-strong)]"
                  title="搜索角色">
            <Search size={13} />
          </button>
          {/* 筛选（我的/官方/全部）—— 放在左侧，和 LibTV 的筛选胶囊同排 */}
          <div className="ml-2 flex items-center gap-1.5">
            {['全部', 'mine', 'official'].map((f) => (
              <button key={f}
                      onClick={() => setFilter(f)}
                      className={`rounded-md border px-2 py-1 text-[11.5px] transition
                        ${filter === f ? 'border-[var(--c-border-strong)] bg-[var(--c-surface-2)] text-[var(--c-fg)]'
                                       : 'border-[var(--c-border)] text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]'}`}>
                {f === '全部' ? '全部' : f === 'mine' ? '我的' : '官方'}
              </button>
            ))}
          </div>
          <div className="ml-auto flex items-center gap-2 text-[var(--c-fg-5)]">
            <button onClick={() => setView('list')} title="列表视图"
                    className={view === 'list' ? 'text-[var(--c-fg)]' : ''}><ListFilter size={15} /></button>
            <button onClick={() => setView('split')} title="双栏视图"
                    className={view === 'split' ? 'text-[var(--c-fg)]' : ''}><Rows3 size={15} /></button>
            <button onClick={() => setView('grid')} title="网格视图"
                    className={view === 'grid' ? 'text-[var(--c-fg)]' : ''}><LayoutGrid size={15} /></button>
          </div>
        </div>

        {/* ③ 内容：横向角色轮播（LibTV 是一排大图 + 左右箭头） */}
        <div className="relative mt-4 flex-1 overflow-hidden px-7">
          <button className="absolute left-2 top-1/2 z-10 -translate-y-1/2 rounded-full
                             border border-[var(--c-border)] bg-[var(--c-surface)]/80 p-1.5
                             text-[var(--c-fg-3)] backdrop-blur transition hover:text-[var(--c-fg)]"
                  title="上一个">
            <ChevronRight size={16} className="rotate-180" />
          </button>
          {filtered.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center gap-3 text-[var(--c-fg-5)]">
              <Smile size={46} strokeWidth={1.2} />
              <div className="text-[13px]">还没有角色</div>
              <div className="text-[11.5px]">创建你的第一个角色，之后生图/生视频都能复用</div>
            </div>
          ) : (
            <div className="flex h-full items-start gap-6 overflow-x-auto pb-3">
              {filtered.map((r) => (
                <div key={r.id}
                     className="group flex w-[200px] shrink-0 flex-col items-center gap-2">
                  <div className="flex h-[320px] w-full items-center justify-center rounded-xl
                                  bg-[var(--c-subtle)]">
                    <Smile size={52} strokeWidth={1} className="text-[var(--c-fg-5)]" />
                  </div>
                  <div className="text-center text-[12.5px] text-[var(--c-fg-2)]">{r.name}</div>
                  {r.note && (
                    <div className="text-center text-[10.5px] text-[var(--c-fg-5)]">{r.note}</div>
                  )}
                </div>
              ))}
            </div>
          )}
          <button className="absolute right-2 top-1/2 z-10 -translate-y-1/2 rounded-full
                             border border-[var(--c-border)] bg-[var(--c-surface)]/80 p-1.5
                             text-[var(--c-fg-3)] backdrop-blur transition hover:text-[var(--c-fg)]"
                  title="下一个">
            <ChevronRight size={16} />
          </button>
        </div>

        {/* ④ 底部操作条 */}
        <div className="flex items-center gap-3 border-t border-[var(--c-border-2)] px-7 py-4">
          {creating ? (
            <div className="flex items-center gap-2">
              <input autoFocus value={name} onChange={(e) => setName(e.target.value)}
                     onKeyDown={(e) => { if (e.key === 'Enter') create(); if (e.key === 'Escape') setCreating(false) }}
                     placeholder="角色名称"
                     className="w-48 rounded-lg border border-[var(--c-border)] bg-[var(--c-surface)]
                                px-2.5 py-1.5 text-[12.5px] text-[var(--c-fg)] outline-none
                                focus:border-[var(--c-accent)]" />
              <button onClick={create} className="rounded-lg bg-[var(--c-fg)] px-3 py-1.5 text-[12px] text-[var(--c-app)]">
                创建
              </button>
              <button onClick={() => setCreating(false)} className="rounded-lg px-2 py-1.5 text-[12px] text-[var(--c-fg-4)]">
                取消
              </button>
            </div>
          ) : (
            <button onClick={() => setCreating(true)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--c-border)]
                               bg-[var(--c-surface)] px-3 py-2 text-[12.5px] text-[var(--c-fg-2)]
                               transition hover:border-[var(--c-border-strong)]">
              <Plus size={14} /> 创建新角色
            </button>
          )}
          <div className="ml-auto flex items-center gap-2">
            <button className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--c-border)]
                               bg-[var(--c-surface)] px-3 py-2 text-[12.5px] text-[var(--c-fg-2)]
                               transition hover:border-[var(--c-border-strong)]">
              <Plus size={14} /> 添加新画布
            </button>
            <button className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--c-border-strong)]
                               bg-[var(--c-fg)] px-3 py-2 text-[12.5px] text-[var(--c-app)]">
              <Smile size={14} /> 编辑角色
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

/* ══════════════════════ 生成历史 ══════════════════════ */

interface HistTask { id: string; status: string; file_id?: string; created_at: string; params?: any }

export function HistoryPanel({ onClose, onInsert }: {
  onClose: () => void
  onInsert?: (fileId: string) => void
}) {
  const [tasks, setTasks] = useState<HistTask[]>([])
  useEffect(() => {
    api.get('/api/tasks').then((r: any) => {
      setTasks((r?.tasks || []).filter((t: HistTask) => t.status === 'done' && t.file_id))
    }).catch(() => { /* ignore */ })
  }, [])

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/55 p-8"
         onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className="nodrag flex h-[600px] w-full max-w-[900px] flex-col overflow-hidden
                      rounded-2xl border border-[var(--c-border)] bg-[var(--c-app)] shadow-2xl">
        <div className="flex items-center gap-2 border-b border-[var(--c-border-2)] px-6 py-4">
          <HistoryIcon size={16} className="text-[var(--c-fg-3)]" />
          <span className="text-[15px] font-medium text-[var(--c-fg)]">生成历史</span>
          <span className="text-[12px] text-[var(--c-fg-5)]">{tasks.length} 条</span>
          <button onClick={onClose} className="ml-auto rounded-lg p-1 text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]">
            <X size={16} />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-5">
          {tasks.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center gap-2 text-[var(--c-fg-5)]">
              <HistoryIcon size={42} strokeWidth={1.2} />
              <div className="text-[13px]">还没有生成记录</div>
            </div>
          ) : (
            <div className="grid grid-cols-4 gap-3">
              {tasks.map((t) => (
                <button key={t.id} onClick={() => onInsert?.(String(t.file_id))}
                        className="group overflow-hidden rounded-xl border border-[var(--c-border-2)]
                                   bg-[var(--c-surface)] text-left hover:border-[var(--c-border-strong)]">
                  <div className="flex h-28 items-center justify-center bg-black/30">
                    <img src={fileRaw(String(t.file_id))} alt="" className="max-h-full max-w-full object-contain" />
                  </div>
                  <div className="px-2.5 py-2 text-[11px] text-[var(--c-fg-4)]">
                    {String(t.params?.prompt || '').slice(0, 22) || t.id}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

/* ══════════════════════ 使用说明 ══════════════════════ */

export function GuideModal({ onClose }: { onClose: () => void }) {
  const items = loadShortcuts()
  const pick = (g: ShortcutGroup) => items.filter((s) => s.group === g)
  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/55 p-8"
         onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className="nodrag max-h-[80vh] w-full max-w-[860px] overflow-y-auto rounded-2xl
                      border border-[var(--c-border)] bg-[var(--c-surface)] p-6 shadow-2xl">
        <div className="mb-4 flex items-center gap-2">
          <BookOpen size={17} className="text-[var(--c-fg-3)]" />
          <span className="text-[15px] font-medium text-[var(--c-fg)]">使用说明</span>
          <button onClick={onClose} className="ml-auto rounded-lg p-1 text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]">
            <X size={16} />
          </button>
        </div>
        <div className="space-y-4 text-[12.5px] leading-[1.9] text-[var(--c-fg-3)]">
          <section>
            <div className="mb-1 text-[13px] font-medium text-[var(--c-fg-2)]">快速上手</div>
            <ul className="list-disc pl-5">
              <li>点左下角白色的 <b>+</b> 添加节点（文本 / 图片 / 视频 / 音频…）。</li>
              <li>空白处右键也能加节点或上传文件；双击空白处加节点。</li>
              <li>节点之间拖动连线即可串联；连上参考图后节点会复用它。</li>
              <li>底部 <MousePointer2 size={11} className="inline" /> 切换操作方式，<Hand size={11} className="inline" /> 抓手工具用空格 + 拖动平移画布。</li>
            </ul>
          </section>
          {(['创作', '移动画布', '其他'] as ShortcutGroup[]).map((g) => (
            <section key={g}>
              <div className="mb-1 text-[13px] font-medium text-[var(--c-fg-2)]">{g}快捷键</div>
              <div className="grid grid-cols-2 gap-x-6 gap-y-1">
                {pick(g).map((s) => (
                  <div key={s.id} className="flex items-center justify-between gap-3">
                    <span>{s.label}</span>
                    <span className="flex items-center gap-1">
                      {s.keys.map((k, i) => (
                        <span key={i} className="flex items-center gap-1">
                          {i > 0 && <span className="text-[10px] text-[var(--c-fg-5)]">+</span>}
                          <KeyCap>{k}</KeyCap>
                        </span>
                      ))}
                    </span>
                  </div>
                ))}
              </div>
            </section>
          ))}
          <section>
            <div className="mb-1 text-[13px] font-medium text-[var(--c-fg-2)]">豆包视频</div>
            <ul className="list-disc pl-5">
              <li>豆包发来参数确认清单时，<b>视频日志</b>里会出现一张表，点「生成」确认开始。</li>
              <li>想停掉就点「取消生成」，节点会回到编辑状态；豆包那边已经开始的那次不会退额度。</li>
              <li>日志按画布保存，刷新或重启服务都不会丢。</li>
            </ul>
          </section>
        </div>
        <div className="mt-5 flex items-center gap-2 border-t border-[var(--c-border-2)] pt-4 text-[12px] text-[var(--c-fg-5)]">
          <Keyboard size={14} /> 快捷键可在底部「键盘」按钮里自定义
        </div>
      </div>
    </div>
  )
}

export { Grid3x3 }
