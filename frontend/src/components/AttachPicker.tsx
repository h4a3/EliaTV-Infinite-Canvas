// AI 对话栏的「添加附件」面板 —— 点输入框左边的 ＋ 展开。
//
// 两段（对齐 LibTV 截图）：
//   1) 本地上传   —— 选本地图片文件
//   2) 素材库添加 —— 从已上传的素材里挑（/api/files）
//
// ⚠️ 附件的**正文（base64）由前端持有**、发送时随请求带上，
//    后端 `_build_content()` 负责拼成 OpenAI 多模态格式。
//    这里只负责「选进来 / 展示 / 移除」，不做任何转换。
//
// 与 SkillPickerPanel / ModelPickerPanel 共用 .mp-* 样式与 anchoredPanel 定位。
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Check, FolderOpen, ImageIcon, Loader2, Plus, Upload, X } from 'lucide-react'
import { useAnchoredPanelPos } from '../anchoredPanel'
import { api, fileRaw } from '../api'

/** 一张待发送的图片附件。
 *  ⚠️ `b64` 是**去掉 data: 前缀的纯 base64** —— 后端会自己拼 `data:{mime};base64,`，
 *     前端再带一遍前缀就会拼成 `data:image/png;base64,data:image/png;base64,...`。
 *     `url` 只用于显示缩略图（可以是 blob: 或素材库地址）。 */
export interface ChatImage {
  id: string
  name: string
  mime: string
  b64: string
  url: string
  /** 来自素材库（false = 本地上传）。素材库的直接复用原始 base64，省一次上传。 */
  fromLibrary: boolean
}

interface FileRow { id: string; name: string; kind: string; size?: number }

/** 单个附件胶囊（缩略图 + 文件名 + ×）。点击 × 移除。 */
function ImageChip({ im, onRemove }: { im: ChatImage; onRemove: () => void }) {
  const [broken, setBroken] = useState(false)
  return (
    <div className="ds-img-chip" title={`${im.name}（点击 × 移除）`}>
      {/* 素材库里可能有些文件取不到 raw，退化成首字母占位而不是碎图 */}
      {broken
        ? <span className="ds-img-chip-fb"><ImageIcon size={13} /></span>
        : <img src={im.url} alt={im.name} onError={() => setBroken(true)} />}
      <span className="ds-img-chip-name truncate">{im.name}</span>
      <button className="ds-chip-x nodrag nopan" title="移除这张图"
              onClick={(e) => { e.stopPropagation(); onRemove() }}>
        <X size={11} strokeWidth={2.5} />
      </button>
    </div>
  )
}

/** 已选附件的胶囊条（渲染在输入框里，Skill 胶囊上方）。 */
export function ChatImageChips(
  { images, onRemove }: { images: ChatImage[]; onRemove: (id: string) => void },
) {
  if (images.length === 0) return null
  return (
    <div className="ds-img-chips">
      {images.map((im) => <ImageChip key={im.id} im={im} onRemove={() => onRemove(im.id)} />)}
    </div>
  )
}

export default function AttachPickerPanel(
  { onPickLocal, onPickLibrary, onClose, anchorRef }:
  {
    /** 点了「本地上传」—— 由父组件开 file input */
    onPickLocal: () => void
    /** 点了「素材库添加」→ 展开下面的素材网格 */
    onPickLibrary: () => void
    onClose: () => void
    anchorRef: React.RefObject<HTMLElement | null>
  },
) {
  const boxRef = useRef<HTMLDivElement>(null)
  const pos = useAnchoredPanelPos(anchorRef, 240)

  // 点外面收起（**排掉锚点按钮** —— 与 Skill 面板同一个坑：
  // mousedown 先跑会把面板关掉，按钮的 click 再 toggle 又弹回来）
  useEffect(() => {
    const h = (e: MouseEvent) => {
      const t = e.target as Node | null
      if (!t) return
      if (boxRef.current?.contains(t)) return
      if (anchorRef.current?.contains(t)) return
      onClose()
    }
    const t = setTimeout(() => document.addEventListener('mousedown', h), 0)
    return () => { clearTimeout(t); document.removeEventListener('mousedown', h) }
  }, [onClose, anchorRef])

  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', h)
    return () => document.removeEventListener('keydown', h)
  }, [onClose])

  return createPortal(
    /* ⚠️ portal 到 body + fixed：AI 对话栏那个 aside 上有 transform，
       不 portal 的话 fixed 的参照系会变成 aside，坐标翻倍飞出屏幕。 */
    <div ref={boxRef} className="mp-panel nodrag nowheel !w-[240px]"
         // ⚠️ `pos.ready` 为 false 时保持隐藏：内容是异步加载的，高度会变；
         //   先显示再重定位 → 用户看到面板「先在这、又跳到那」。
         //   等尺寸稳定（连续两次高度差≤1px）才一次性出现在最终位置。
         // ⚠️ 用 `bottom` 锚定（不是 top）：底边永远贴住按钮，内容变高也不动 → 零抖动。
         style={pos ? { left: pos.left, bottom: pos.bottom, maxHeight: pos.maxH } : { visibility: 'hidden' }}
         onWheel={(e) => e.stopPropagation()}
         onDoubleClick={(e) => e.stopPropagation()}>
      <div className="mp-list !p-1">
        <button className="mp-item" onClick={(e) => { e.stopPropagation(); onClose(); onPickLocal() }}>
          <span className="mp-ico"><Upload size={15} /></span>
          <span className="mp-txt"><b>本地上传</b></span>
          <Plus size={13} className="mp-add" />
        </button>
        <button className="mp-item" onClick={(e) => { e.stopPropagation(); onClose(); onPickLibrary() }}>
          <span className="mp-ico"><FolderOpen size={15} /></span>
          <span className="mp-txt"><b>素材库添加</b></span>
          <Plus size={13} className="mp-add" />
        </button>
      </div>
    </div>,
    document.body,
  )
}

/* ══ 素材库选择面板 ═══════════════════════════════════════════════════ */

export function LibraryPickerPanel(
  { onPick, onClose, anchorRef }:
  {
    onPick: (im: ChatImage) => void
    onClose: () => void
    anchorRef: React.RefObject<HTMLElement | null>
  },
) {
  const [files, setFiles] = useState<FileRow[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState('')
  const [busyId, setBusyId] = useState('')
  const boxRef = useRef<HTMLDivElement>(null)
  const pos = useAnchoredPanelPos(anchorRef, 420)

  useEffect(() => {
    let stop = false
    setLoading(true)
    api.get('/api/files')
      .then((r: { files?: FileRow[] }) => {
        if (stop) return
        // 只列图片：对话栏的附件走的是视觉模型，视频/音频塞进去没有意义
        setFiles((r.files || []).filter((f) => f.kind === 'image'))
        setLoading(false)
      })
      .catch((e: Error) => { if (!stop) { setErr(String(e.message || e)); setLoading(false) } })
    return () => { stop = true }
  }, [])

  useEffect(() => {
    const h = (e: MouseEvent) => {
      const t = e.target as Node | null
      if (!t) return
      if (boxRef.current?.contains(t)) return
      if (anchorRef.current?.contains(t)) return
      onClose()
    }
    const t = setTimeout(() => document.addEventListener('mousedown', h), 0)
    return () => { clearTimeout(t); document.removeEventListener('mousedown', h) }
  }, [onClose, anchorRef])

  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', h)
    return () => document.removeEventListener('keydown', h)
  }, [onClose])

  /* 取素材的 base64。
     ⚠️ 走 `/raw` 而不是 `<img src>` + canvas：素材库里可能有跨域限制，
        canvas.toDataURL 会抛 SecurityError，getImageData 也拿不到像素。 */
  const pick = async (f: FileRow) => {
    setBusyId(f.id)
    try {
      const resp = await fetch(fileRaw(f.id))
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
      const blob = await resp.blob()
      const b64 = await blobToBase64(blob)
      onPick({
        id: `lib:${f.id}`,
        name: f.name || f.id,
        mime: blob.type || 'image/png',
        b64: stripDataPrefix(b64),
        url: fileRaw(f.id),
        fromLibrary: true,
      })
      onClose()
    } catch (e) {
      setErr(`读取「${f.name}」失败：${(e as Error).message || e}`)
    } finally {
      setBusyId('')
    }
  }

  return createPortal(
    <div ref={boxRef} className="mp-panel nodrag nowheel !w-[420px]"
         // ⚠️ `pos.ready` 为 false 时保持隐藏：内容是异步加载的，高度会变；
         //   先显示再重定位 → 用户看到面板「先在这、又跳到那」。
         //   等尺寸稳定（连续两次高度差≤1px）才一次性出现在最终位置。
         // ⚠️ 用 `bottom` 锚定（不是 top）：底边永远贴住按钮，内容变高也不动 → 零抖动。
         style={pos ? { left: pos.left, bottom: pos.bottom, maxHeight: pos.maxH } : { visibility: 'hidden' }}
         onWheel={(e) => e.stopPropagation()}
         onDoubleClick={(e) => e.stopPropagation()}>
      <div className="mp-head">
        <span className="mp-title">从素材库添加</span>
        <button className="mp-refresh" title="刷新素材库" onClick={() => {
          setLoading(true); setErr('')
          api.get('/api/files')
            .then((r: { files?: FileRow[] }) => {
              setFiles((r.files || []).filter((f) => f.kind === 'image')); setLoading(false)
            })
            .catch(() => setLoading(false))
        }}>
          <Loader2 size={12} className={loading ? 'animate-spin' : ''} />
        </button>
      </div>

      {loading && <div className="mp-empty"><Loader2 size={14} className="animate-spin" /> 正在读取素材库…</div>}
      {err && <div className="mp-empty"><div>{err}</div></div>}
      {/* AGENTS.md 6：上传按钮就在上方，不再用一行小字教用户点哪里 */}
      {files && files.length === 0 && !loading && (
        <div className="mp-empty">
          <div>素材库里还没有图片</div>
        </div>
      )}
      {files && files.length > 0 && (
        <div className="lib-grid">
          {files.map((f) => (
            <button key={f.id} className="lib-cell" title={f.name}
                    disabled={!!busyId}
                    onClick={(e) => { e.stopPropagation(); pick(f) }}>
              <img src={fileRaw(f.id)} alt={f.name} loading="lazy" />
              <span className="lib-cap truncate">{f.name}</span>
              {busyId === f.id && <span className="lib-busy"><Loader2 size={13} className="animate-spin" /></span>}
            </button>
          ))}
        </div>
      )}
    </div>,
    document.body,
  )
}

/* ══ base64 工具 ═══════════════════════════════════════════════════════ */

/** File/Blob → base64（**去掉 data: 前缀**）。
 *  ⚠️ FileReader 读出来的是 `data:image/png;base64,xxx`，
 *     而后端 `_build_content` 会自己拼前缀，所以这里必须剥掉。 */
export function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader()
    r.onload = () => resolve(String(r.result || ''))
    r.onerror = () => reject(new Error('读取文件失败'))
    r.readAsDataURL(blob)
  })
}
export function stripDataPrefix(b64: string): string {
  const i = b64.indexOf(',')
  return i >= 0 ? b64.slice(i + 1) : b64
}

/** 校验一张待发送的图片。
 *  ⚠️ 体积上限 8MB：base64 之后约 ×1.34，再叠加 history 与 skill 正文，
 *     太大会被网关拒掉（表现为 413 或直接断流）。超限要在**选中时**就拦，
 *     等到发送失败再报错，用户已经白填了半天内容。 */
export const MAX_IMG_BYTES = 8 * 1024 * 1024
export const IMG_ACCEPT = 'image/png,image/jpeg,image/webp,image/gif,image/bmp'