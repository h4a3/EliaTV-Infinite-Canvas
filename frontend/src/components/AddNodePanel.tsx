// 「添加节点」面板（1:1 对齐 LibTV 的 dock 加号面板，用户 2026-10-21 参考图）
// 版式：标题「添加节点」+ 搜索图标 → 大图标列表（带 Beta / NEW / SD 2.5 徽标）→
//       分组标题「添加资源」→ 上传 / 从生成历史选择。
import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  FileText, Image as ImageIcon, Film, Music, ScrollText, Table2, Shapes,
  Search, Upload, History as HistoryIcon, ChevronRight, X,
} from 'lucide-react'

/** 面板宽度（定位时按它做居中，别写死第二份） */
export const ADD_PANEL_W = 218

export interface AddNodeItem {
  key: string
  label: string
  icon: typeof FileText
  /** 徽标：Beta / NEW / SD 2.5 之类 */
  badge?: string
  badgeTone?: 'grey' | 'blue' | 'teal'
  /** 右侧箭头（LibTV 里「脚本 / 素材库」有子菜单） */
  arrow?: boolean
  disabled?: boolean
  onPick: () => void
}

export interface AddNodeSection {
  title?: string
  items: AddNodeItem[]
}

export function AddNodePanel({
  sections, onClose, style,
}: {
  sections: AddNodeSection[]
  onClose: () => void
  style?: React.CSSProperties
}) {
  const [q, setQ] = useState('')
  const [showSearch, setShowSearch] = useState(false)
  const ref = useRef<HTMLDivElement | null>(null)

  // 点外面关闭
  /* ⚠️⚠️ 必须**排除触发按钮**（dock 的白底「+」）：
     mousedown 先于 click 跑 —— 如果这里把面板关了，紧接着按钮的 click 又 toggle 打开，
     用户就看到「点了没反应、关不掉」（这个坑在 Skill/模型/附件面板都踩过）。
     触发按钮上打了 `data-add-trigger` 标记，这里按它排除。 */
  useEffect(() => {
    const h = (e: MouseEvent) => {
      const t = e.target as Node | null
      if (!t) return
      if (ref.current?.contains(t)) return
      if ((t as HTMLElement).closest?.('[data-add-trigger]')) return
      onClose()
    }
    /* ⚠️ 必须用**捕获阶段**（第三个参数 true）：
       画布上的节点/画布自己会 `stopPropagation()`（节点拖拽、框选都要拦事件），
       挂在 window **冒泡阶段**的监听器就收不到了 → 点画布空白、菜单关不掉
       （实测：点空白画布，面板纹丝不动）。
       捕获阶段在 stopPropagation 之前触发 → 一定能收到。 */
    window.addEventListener('mousedown', h, true)
    return () => window.removeEventListener('mousedown', h, true)
  }, [onClose])

  // Esc 关闭
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  const badgeCls = (tone?: string) =>
    tone === 'blue' ? 'bg-[var(--c-accent)]/20 text-[var(--c-accent-text)]'
      : tone === 'teal' ? 'bg-[#2b7f8f]/30 text-[#7fd7e8]'
        : 'bg-[var(--c-surface-2)] text-[var(--c-fg-3)]'

  const hit = (s: AddNodeSection) => !q
    ? s
    : {
      ...s,
      items: s.items.filter((i) => i.label.toLowerCase().includes(q.toLowerCase())),
    }

  return (
    <div ref={ref}
         /* ⚠️ data-add-panel / data-add-search：给「Ctrl+F 搜索」快捷键用
            （2026-10-25 QA）。原来靠 class 选择器找面板，一改样式就失效。 */
         data-add-panel
         className="nodrag pointer-events-auto fixed z-[70] rounded-2xl
                    border border-[var(--c-border)] bg-[var(--c-surface)] p-2 shadow-2xl"
         style={{ ...style, width: ADD_PANEL_W }}>
      {/* 标题行 */}
      <div className="flex items-center gap-2 px-2.5 pb-1 pt-1">
        {showSearch ? (
          <div className="flex flex-1 items-center gap-1.5 rounded-lg border border-[var(--c-border)]
                          bg-[var(--c-app)] px-2 py-1">
            <Search size={12} className="text-[var(--c-fg-5)]" />
            <input autoFocus value={q} onChange={(e) => setQ(e.target.value)}
                   placeholder="搜索节点"
                   className="w-full bg-transparent text-[12.5px] text-[var(--c-fg)] outline-none" />
          </div>
        ) : (
          <span className="text-[13px] text-[var(--c-fg-4)]">添加节点</span>
        )}
        <button onClick={() => setShowSearch((v) => !v)}
                data-add-search
                className="rounded-md p-1 text-[var(--c-fg-4)] transition hover:bg-[var(--c-hover)]"
                title="搜索">
          {showSearch ? <X size={14} /> : <Search size={14} />}
        </button>
      </div>

      {/* 节点列表 */}
      {sections.map((sec, si) => {
        const items = hit(sec).items
        if (!items.length) return null
        return (
          <div key={si}>
            {sec.title && (
              <div className="px-2.5 pb-1 pt-2.5 text-[12px] text-[var(--c-fg-5)]">{sec.title}</div>
            )}
            {items.map((it) => (
              <button key={it.key}
                      disabled={it.disabled}
                      onClick={() => { if (!it.disabled) { it.onPick(); onClose() } }}
                      className={`flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left transition
                        ${it.disabled ? 'cursor-not-allowed opacity-40' : 'hover:bg-[var(--c-hover)]'}`}>
                <it.icon size={19} strokeWidth={1.7} className="shrink-0 text-[var(--c-fg-2)]" />
                <span className="min-w-0 flex-1 truncate text-[14px] text-[var(--c-fg)]">{it.label}</span>
                {it.badge && (
                  <span className={`shrink-0 rounded-md px-1.5 py-0.5 text-[10.5px] font-medium ${badgeCls(it.badgeTone)}`}>
                    {it.badge}
                  </span>
                )}
                {it.arrow && (
                  <ChevronRight size={15} className="shrink-0 text-[var(--c-fg-4)]" />
                )}
              </button>
            ))}
          </div>
        )
      })}
    </div>
  )
}

export { FileText, ImageIcon, Film, Music, ScrollText, Table2, Shapes, Upload, HistoryIcon }
export type { ReactNode }
