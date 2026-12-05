// 素材库：显示已上传的图片/视频文件（2026-10-18 改成居中「选择图片」弹窗）。
//
// 形态按用户给的 LibTV 截图对齐：
//   顶部标题栏「选择图片」+ 右侧 ✕
//   第二行：左侧来源页签（LibTV / LibTV 生成器 / WebUI / ComfyUI / AI应用）
//          右侧「已选 N/M 张」
//   第三行：类型页签（图片 / 视频 / 音频）
//   中间：可多选的网格
//   底部：分页（‹ 1 › + 每页条数 + 跳页）+ 右侧「确定」
//
// ⚠️ 为什么从侧边栏改成弹窗：用户要在这个面板里**挑文件放进节点**，
//    300px 的侧边栏放不下网格，还挡住画布。
import { useEffect, useMemo, useState } from 'react'
import { Film, Music, RefreshCw, X, RotateCcw,
} from 'lucide-react'
import { api, fileRaw } from '../api'

interface FileItem {
  id: string
  name: string
  mime: string
  kind: string
  size: number
  created_at: string
  /** 被删节点引用而隐藏的文件（后端 deleted_at 非空）—— 可恢复 */
  deleted_at?: string | null
}

/** 左侧来源页签（用户截图里的那排）。只有 EliaTV 真正接了素材库，
 *  其余是占位 —— 点它们不做事，不能假装能用。 */
const SOURCES = [
  { id: 'libtv', label: 'EliaTV', on: true },
  { id: 'libtv-gen', label: 'EliaTV 生成器', on: false },
  { id: 'webui', label: 'WebUI', on: false },
  { id: 'comfyui', label: 'ComfyUI', on: false },
  { id: 'aiapp', label: 'AI应用', on: false },
]

/** 类型页签 → 对应 kind */
const TABS = [
  { id: 'image', label: '图片' },
  { id: 'video', label: '视频' },
  { id: 'audio', label: '音频' },
] as const

type TabId = (typeof TABS)[number]['id']

const PAGE_SIZES = [15, 30, 60, 120]

export default function FileLibrary({
  onClose,
  onPick,
}: {
  onClose: () => void
  /** 选好点「确定」时回调；不传就只有浏览功能 */
  onPick?: (ids: string[], files: FileItem[]) => void
}) {
  const [files, setFiles] = useState<FileItem[]>([])
  const [loading, setLoading] = useState(false)
  const [src, setSrc] = useState('libtv')
  const [tab, setTab] = useState<TabId>('image')
  const [picked, setPicked] = useState<string[]>([])
  const [page, setPage] = useState(1)
  const [size, setSize] = useState(15)
  const [jump, setJump] = useState('')

  const [showDeleted, setShowDeleted] = useState(false)
  const deletedCount = files.filter((f) => f.deleted_at).length

  const load = async () => {
    setLoading(true)
    try {
      /* ⚠️ 2026-10-21：把后端已有的「恢复被删文件」接进前端 ——
         画布上删掉节点时，对应文件会从素材库隐藏（deleted_at 非空），
         撤销那次删除就能恢复。之前前端**完全没有恢复入口**，文件等于"消失"了。 */
      const r = await api.get('/api/files?include_deleted=1')
      setFiles((r.files || []).filter(
        (f: FileItem) => f.kind === 'image' || f.kind === 'video' || f.kind === 'audio',
      ))
    } catch { /* ignore */ }
    finally { setLoading(false) }
  }

  /** 恢复一个被隐藏的文件（后端 POST /api/files/{id}/restore） */
  const restore = async (id: string) => {
    try { await api.post(`/api/files/${id}/restore`, {}); await load() } catch { /* ignore */ }
  }

  useEffect(() => { load() }, [])

  useEffect(() => {
    const onRefresh = () => load()
    window.addEventListener('file-library:refresh', onRefresh)
    return () => window.removeEventListener('file-library:refresh', onRefresh)
  }, [])

  /* 已删除（被节点删除连带隐藏）的文件默认不显示，勾了「显示已删除」才出现，
     旁边给一个「恢复」按钮（后端 restore 接口）。 */
  const shown = useMemo(
    () => files.filter((f) => f.kind === tab && (showDeleted || !f.deleted_at)),
    [files, tab, showDeleted],
  )
  const total = shown.length
  const pages = Math.max(1, Math.ceil(total / size))
  const cur = Math.min(page, pages)
  const rows = useMemo(
    () => shown.slice((cur - 1) * size, cur * size),
    [shown, cur, size],
  )

  const toggle = (id: string) => {
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center bg-black/55 p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div
        className="flex h-[min(760px,88vh)] w-[min(1080px,94vw)] flex-col overflow-hidden rounded-2xl border border-[var(--c-border)] bg-[var(--c-surface)] shadow-2xl"
        onMouseDown={(e) => e.stopPropagation()}
      >
        {/* 标题栏 */}
        <div className="flex items-center gap-2 border-b border-[var(--c-border)] px-5 py-3.5">
          <span className="text-[15px] font-medium text-[var(--c-fg)]">选择图片</span>
          <span className="ml-auto flex items-center gap-1.5">
            {deletedCount > 0 && (
          <button className="node-toolbar-btn" title="显示被画布删除连带隐藏的文件"
                  onClick={() => setShowDeleted((v) => !v)}>
            <RotateCcw size={13} className={showDeleted ? 'text-[var(--c-accent)]' : ''} />
          </button>
        )}
        <button className="node-toolbar-btn" title="刷新" onClick={load}>
              <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            </button>
            <button className="node-toolbar-btn" title="关闭" onClick={onClose}>
              <X size={15} />
            </button>
          </span>
        </div>

        {/* 来源页签 + 已选计数 */}
        <div className="flex items-center gap-2 px-5 pt-3">
          {SOURCES.map((s) => (
            <button
              key={s.id}
              title={s.on ? undefined : '暂未接入'}
              onClick={() => { if (s.on) setSrc(s.id) }}
              className={`rounded-lg px-2.5 py-1 text-[12.5px] transition ${
                src === s.id
                  ? 'bg-[var(--c-overlay)] font-medium text-[var(--c-fg)]'
                  : 'text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]'}`}
            >
              {s.label}
            </button>
          ))}
          <span className="ml-auto text-[12px] text-[var(--c-fg-4)]">
            已选 <b className="text-[var(--c-fg)]">{picked.length}</b>/{total} 张
          </span>
        </div>

        {/* 类型页签 */}
        <div className="flex items-center gap-1.5 px-5 pt-2.5">
          {TABS.map((t) => (
            <button
              key={t.id}
              onClick={() => { setTab(t.id); setPage(1) }}
              className={`rounded-lg px-2.5 py-1 text-[12.5px] transition ${
                tab === t.id
                  ? 'bg-[var(--c-overlay)] font-medium text-[var(--c-fg)]'
                  : 'text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]'}`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {/* 网格 */}
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-3">
          {rows.length === 0 && (
            <div className="pt-20 text-center text-[12.5px] leading-7 text-[var(--c-fg-5)]">
              暂无{TABS.find((t) => t.id === tab)?.label}素材<br />
              右键 → 上传，或先生成后再来挑
            </div>
          )}
          <div className="grid grid-cols-[repeat(auto-fill,minmax(150px,1fr))] gap-3">
            {rows.map((f) => {
              const on = picked.includes(f.id)
              return (
                <button
                  key={f.id}
                  onClick={() => toggle(f.id)}
                  className={`group relative aspect-square overflow-hidden rounded-xl border-2 transition ${
                    on
                      ? 'border-[var(--c-accent)]'
                      : 'border-transparent hover:border-[var(--c-border-strong)]'}`}
                >
                  {f.kind === 'image' ? (
                    <img src={fileRaw(f.id)} alt={f.name} className="h-full w-full object-cover" />
                  ) : f.kind === 'video' ? (
                    <video
                      src={fileRaw(f.id)} muted playsInline preload="metadata"
                      className="h-full w-full bg-black object-cover"
                    />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center bg-[var(--c-overlay)]">
                      <Music size={26} className="text-[var(--c-fg-3)]" />
                    </div>
                  )}
                  {f.kind === 'video' && (
                    <span className="pointer-events-none absolute bottom-1.5 left-1.5 rounded bg-black/60 p-1 text-white">
                      <Film size={12} />
                    </span>
                  )}
                  {on && (
                    <span className="absolute right-1.5 top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-[var(--c-accent)] text-[11px] text-white">
                      ✓
                    </span>
                  )}
                  {f.deleted_at && (
                    /* 已被画布删除连带隐藏 → 给一个「恢复」入口（后端 restore 接口） */
                    <span className="absolute inset-0 flex items-center justify-center bg-black/55">
                      <span
                        role="button"
                        onClick={(e) => { e.stopPropagation(); void restore(f.id) }}
                        className="rounded-lg border border-[var(--c-border-strong)] bg-[var(--c-surface)]
                                   px-2.5 py-1 text-[11.5px] text-[var(--c-fg)]">
                        恢复
                      </span>
                    </span>
                  )}
                  <span className="pointer-events-none absolute inset-x-0 bottom-0 truncate px-2 py-1 text-[11px] text-white opacity-0 transition group-hover:bg-black/55 group-hover:opacity-100">
                    {f.name}
                  </span>
                </button>
              )
            })}
          </div>
        </div>

        {/* 分页 + 确定 */}
        <div className="flex items-center gap-2 border-t border-[var(--c-border)] px-5 py-3">
          <button className="node-toolbar-btn" disabled={cur <= 1}
                  onClick={() => setPage(cur - 1)} title="上一页">‹</button>
          <span className="min-w-[26px] rounded-lg bg-[var(--c-overlay)] px-2 py-1 text-center text-[12.5px]">
            {cur}
          </span>
          <button className="node-toolbar-btn" disabled={cur >= pages}
                  onClick={() => setPage(cur + 1)} title="下一页">›</button>
          <select
            value={size}
            onChange={(e) => { setSize(+e.target.value); setPage(1) }}
            className="rounded-lg border border-[var(--c-border)] bg-[var(--c-surface)] px-2 py-1 text-[12px] text-[var(--c-fg-2)]"
          >
            {PAGE_SIZES.map((n) => <option key={n} value={n}>{n}条/页</option>)}
          </select>
          <span className="text-[12px] text-[var(--c-fg-4)]">跳至</span>
          <input
            value={jump}
            onChange={(e) => setJump(e.target.value.replace(/\D/g, ''))}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                setPage(Math.min(pages, Math.max(1, +jump || 1)))
                setJump('')
              }
            }}
            className="w-14 rounded-lg border border-[var(--c-border)] bg-[var(--c-surface)] px-2 py-1 text-center text-[12px] text-[var(--c-fg)] outline-none focus:border-[var(--c-border-strong)]"
          />
          <span className="text-[12px] text-[var(--c-fg-4)]">页</span>

          <button
            onClick={() => {
              const got = shown.filter((f) => picked.includes(f.id))
              onPick?.(picked, got)
              onClose()
            }}
            disabled={!onPick || picked.length === 0}
            className="ml-auto rounded-xl bg-[var(--c-fg)] px-5 py-1.5 text-[13px] font-medium text-[var(--c-app)] transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-35"
          >
            确定
          </button>
        </div>
      </div>
    </div>
  )
}
