// 素材详情面板（1:1 对齐 LibTV 的大图详情页，用户 2026-10-21 参考图）
// 布局：左侧大图占满，右侧信息栏（标题/✕、创作者、创建于、评级★、生成信息⧉、
//       提示词、模型·比例·清晰度 标签），底部四个操作按钮。
import { useEffect, useState } from 'react'
import {
  X, Star, Copy, Trash2, Download, FolderPlus, Plus, Settings2,
} from 'lucide-react'
import { api, fileRaw } from '../api'

interface FileRow {
  id: string; name: string; kind: string; mime: string; size: number
  created_at: string; rating?: number
}
interface GenInfo {
  prompt?: string; model?: string; ratio?: string; clarity?: string
  duration?: number; task_id?: string; created_at?: string
}

export default function MediaDetailModal({ fileId, onClose, onChanged }: {
  fileId: string
  onClose: () => void
  onChanged?: () => void
}) {
  const [file, setFile] = useState<FileRow | null>(null)
  const [creator, setCreator] = useState('我')
  const [gen, setGen] = useState<GenInfo>({})
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)

  const load = async () => {
    try {
      const r: any = await api.get(`/api/files/${fileId}/detail`)
      setFile(r.file)
      setCreator(r.creator || '我')
      setGen(r.gen || {})
    } catch { /* ignore */ }
  }
  useEffect(() => { void load() /* eslint-disable-next-line */ }, [fileId])

  // Esc 关闭
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  const rating = file?.rating ?? 0

  const setRating = async (n: number) => {
    const next = rating === n ? 0 : n
    setFile((f) => (f ? { ...f, rating: next } : f))
    try {
      await api.patch(`/api/files/${fileId}`, { rating: next })
      onChanged?.()
    } catch { /* ignore */ }
  }

  const copyPrompt = async () => {
    if (!gen.prompt) return
    try {
      await navigator.clipboard.writeText(gen.prompt)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    } catch { /* ignore */ }
  }

  const remove = async () => {
    if (!window.confirm('删除这个素材？文件会从磁盘和素材库一起移除，且无法恢复。')) return
    setBusy(true)
    try {
      await api.del(`/api/files/${fileId}`)
      onChanged?.()
      onClose()
    } catch { /* ignore */ } finally { setBusy(false) }
  }

  /** 新建画布并把这张素材放进去 */
  const addToNewCanvas = async () => {
    setBusy(true)
    try {
      const c: any = await api.post('/api/canvases', { name: '未命名画布' })
      const cid = c?.id || c?.canvas?.id
      if (!cid) return
      const kind = file?.kind === 'video' ? 'video' : 'image'
      await api.put(`/api/canvases/${cid}/graph`, {
        nodes: [{
          id: `n${Date.now().toString(36)}`,
          type: kind,
          position: { x: 120, y: 120 },
          data: { title: file?.name || '', content: '', fileId: fileId, meta: {} },
        }],
        edges: [], viewport: { x: 0, y: 0, zoom: 1 },
        deletedNodeIds: [], deletedEdgeIds: [], baseRevision: 0,
      })
      window.location.hash = `#/c/${cid}`
      onClose()
    } catch { /* ignore */ } finally { setBusy(false) }
  }

  const kindLabel = file?.kind === 'video' ? '视频' : file?.kind === 'audio' ? '音频' : '图片'
  const createdAt = file?.created_at ? String(file.created_at).replace('T', ' ').slice(0, 16) : '-'

  return (
    /* ⚠️ 2026-10-21 用户：「不是全屏 UI」——
       之前是 fixed inset-0 铺满整屏（大图顶到屏幕边缘），看着像"切了个应用"。
       LibTV 参考图里是**一块居中的大面板**，四周能看到下面的页面（带一层压暗）。
       ✅ 改成：半透明遮罩 + 居中面板（1180×min(760, 88vh)），四周留出页面。 */
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/55 p-6"
         onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className="flex h-[min(760px,88vh)] w-[min(1180px,94vw)] overflow-hidden
                      rounded-2xl border border-[var(--c-border)] bg-[var(--c-surface)]
                      shadow-2xl">
      {/* 左：大图 */}
      <div className="flex min-w-0 flex-1 items-center justify-center bg-[var(--c-overlay,#0b0b0b)] p-6">
        {file?.kind === 'video' ? (
          <video src={fileRaw(fileId)} controls className="max-h-full max-w-full" />
        ) : file?.kind === 'audio' ? (
          <audio src={fileRaw(fileId)} controls className="w-[520px]" />
        ) : (
          <img src={fileRaw(fileId)} alt={file?.name || ''} className="max-h-full max-w-full object-contain" />
        )}
      </div>

      {/* 右：信息栏 */}
      <aside className="flex w-[340px] shrink-0 flex-col border-l border-[var(--c-border)]
                        bg-[var(--c-surface)] px-5 py-5">
        <div className="flex items-center">
          <span className="text-[15px] font-medium text-[var(--c-fg)]">{kindLabel}</span>
          <button onClick={onClose} className="ml-auto rounded-lg p-1 text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]">
            <X size={16} />
          </button>
        </div>

        <dl className="mt-4 space-y-2.5 text-[12.5px]">
          <div className="flex items-center gap-3">
            <dt className="w-14 shrink-0 text-[var(--c-fg-4)]">创作者</dt>
            <dd className="min-w-0 flex-1 truncate text-right text-[var(--c-fg-2)]">{creator}</dd>
          </div>
          <div className="flex items-center gap-3">
            <dt className="w-14 shrink-0 text-[var(--c-fg-4)]">创建于</dt>
            <dd className="min-w-0 flex-1 truncate text-right text-[var(--c-fg-2)]">{createdAt}</dd>
          </div>
          <div className="flex items-center gap-3">
            <dt className="w-14 shrink-0 text-[var(--c-fg-4)]">评级</dt>
            <dd className="flex flex-1 items-center justify-end gap-0.5">
              {[1, 2, 3, 4, 5].map((n) => (
                <button key={n} title={`评 ${n} 星`} onClick={() => void setRating(n)}
                        className="p-0.5 transition hover:scale-110">
                  <Star size={15}
                        className={n <= rating ? 'fill-[var(--c-warn,#e0a800)] text-[var(--c-warn,#e0a800)]'
                                              : 'text-[var(--c-fg-5)]'} />
                </button>
              ))}
            </dd>
          </div>
          <div className="flex items-center gap-3">
            <dt className="w-14 shrink-0 text-[var(--c-fg-4)]">生成信息</dt>
            <dd className="flex flex-1 items-center justify-end">
              {gen.prompt && (
                <button title="复制提示词" onClick={() => void copyPrompt()}
                        className="rounded-md p-1 text-[var(--c-fg-4)] transition hover:bg-[var(--c-hover)] hover:text-[var(--c-fg)]">
                  {copied ? <span className="text-[11px] text-[var(--c-ok)]">已复制</span> : <Copy size={14} />}
                </button>
              )}
            </dd>
          </div>
        </dl>

        {gen.prompt && (
          <div className="mt-4 rounded-xl bg-[var(--c-subtle)] px-3 py-2.5 text-[12.5px] leading-[1.7] text-[var(--c-fg-2)]">
            {gen.prompt}
          </div>
        )}

        {(gen.model || gen.ratio || gen.clarity) && (
          <div className="mt-3 flex flex-wrap items-center gap-2 text-[11.5px] text-[var(--c-fg-4)]">
            {gen.model && (
              <span className="inline-flex items-center gap-1 rounded-md bg-[var(--c-surface-2)] px-2 py-1">
                <Settings2 size={11} /> {gen.model}
              </span>
            )}
            {gen.ratio && (
              <span className="rounded-md bg-[var(--c-surface-2)] px-2 py-1">{gen.ratio}</span>
            )}
            {gen.clarity && (
              <span className="rounded-md bg-[var(--c-surface-2)] px-2 py-1">{gen.clarity}</span>
            )}
          </div>
        )}

        {/* 底部操作 */}
        <div className="mt-auto space-y-2 pt-6">
          <div className="grid grid-cols-2 gap-2">
            <button disabled
                    title="（暂未实现）保存到资产"
                    className="inline-flex cursor-not-allowed items-center justify-center gap-1.5
                               rounded-lg border border-[var(--c-border)] bg-[var(--c-surface)]
                               px-3 py-2 text-[12.5px] text-[var(--c-fg-4)] opacity-50">
              <FolderPlus size={13} /> 保存到资产
            </button>
            <button onClick={() => void addToNewCanvas()} disabled={busy}
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg border
                               border-[var(--c-border)] bg-[var(--c-surface)] px-3 py-2
                               text-[12.5px] text-[var(--c-fg-2)] transition
                               hover:border-[var(--c-border-strong)] disabled:opacity-50">
              <Plus size={13} /> 新建画布添加
            </button>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <button onClick={() => void remove()} disabled={busy}
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg border
                               border-[var(--c-danger-border,#5b2626)] px-3 py-2 text-[12.5px]
                               text-[var(--c-danger)] transition hover:bg-[var(--c-danger-bg)] disabled:opacity-50">
              <Trash2 size={13} /> 删除
            </button>
            <a href={fileRaw(fileId)} download={file?.name || ''}
               className="inline-flex items-center justify-center gap-1.5 rounded-lg border
                          border-[var(--c-border)] bg-[var(--c-surface)] px-3 py-2
                          text-[12.5px] text-[var(--c-fg-2)] transition hover:border-[var(--c-border-strong)]">
              <Download size={13} /> 下载
            </a>
          </div>
        </div>
      </aside>
      </div>
    </div>
  )
}
