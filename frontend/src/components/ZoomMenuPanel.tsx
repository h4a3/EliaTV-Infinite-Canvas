// 画布缩放菜单 —— 点左下角的缩放数字展开（用户 2026-10-18 给了 LibTV 参考图）。
//
// 形态对齐参考图：
//   ┌────────────────────────┐
//   │  100              %   │   ← 百分比输入框（可直接改数字）
//   ├────────────────────────┤
//   │  放大            ⌘ +   │
//   │  缩小            ⌘ -   │
//   │  适合屏幕        ⌘ 0   │
//   ├────────────────────────┤
//   │  缩放至 50%            │
//   │  缩放至 100%           │
//   │  缩放至 800%           │
//   └────────────────────────┘
//
// ⚠️ 定位复用 `useAnchoredPanelPos`（锚点 = 左下角那个缩放数字）。
//    它的垂直定位用 CSS `bottom` 锚定、左右居中对齐按钮中心线，
//    与 Skill / 模型 / 附件面板是同一套 —— 展开方向统一向上。
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Maximize2, Minus, Plus } from 'lucide-react'
import { useAnchoredPanelPos } from '../anchoredPanel'

/** 预设档位（参考图里就是这三个）。800% 是为了让超小节点也能看清细节。 */
const PRESETS = [50, 100, 800]

/** 缩放上下限。与 React Flow 的 minZoom/maxZoom 对齐，别让菜单能设出非法值。 */
const MIN_ZOOM = 0.1      // 10%
const MAX_ZOOM = 8        // 800%

export default function ZoomMenuPanel(
  { zoom, onZoom, onFit, anchorRef, onClose }:
  {
    /** 当前缩放（0.1 ~ 8） */
    zoom: number
    /** 设定缩放；实现方负责围绕画布中心缩放 */
    onZoom: (z: number) => void
    /** 适合屏幕 */
    onFit: () => void
    anchorRef: React.RefObject<HTMLElement | null>
    onClose: () => void
  },
) {
  const boxRef = useRef<HTMLDivElement>(null)
  // 宽 248：与参考图比例接近，也要放得下「适合屏幕 + ⌘0」这一行
  const pos = useAnchoredPanelPos(anchorRef, 248)
  const [text, setText] = useState(String(Math.round(zoom * 100)))

  /* zoom 变化（滚轮缩放 / 快捷键）→ 同步输入框。
   * ⚠️ 只在**用户没在编辑**时才覆盖，否则会把正在输入的「12」打断成「1」。 */
  useEffect(() => {
    const cur = Math.round(zoom * 100)
    setText((t) => (t.endsWith('%') || t === '' ? String(cur) : t))
  }, [zoom])

  /** 输入框提交：接受「80」「80%」「0.8」三种写法，回车或失焦都生效。 */
  const commit = () => {
    const raw = text.trim().replace('%', '')
    let n = parseFloat(raw)
    if (!isFinite(n) || n <= 0) { setText(String(Math.round(zoom * 100))); return }
    // 写成 0.8 那样的小数就按比例理解；>=1 的一律当百分数
    if (n > 0 && n < 1) n = n * 100
    const pct = Math.min(MAX_ZOOM * 100, Math.max(MIN_ZOOM * 100, n))
    onZoom(pct / 100)
    setText(String(Math.round(pct)))
  }

  /** 相对缩放：以画布中心为锚点，按倍率缩放。 */
  const step = (mul: number) => {
    onZoom(Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, zoom * mul)))
  }

  // 点外面收起（**排掉锚点按钮** —— 与其它面板同一个坑：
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
    <div ref={boxRef} className="zoom-menu nodrag nowheel"
         style={pos ? { left: pos.left, bottom: pos.bottom, maxHeight: pos.maxH }
                     : { visibility: 'hidden' }}
         onWheel={(e) => e.stopPropagation()}
         onDoubleClick={(e) => e.stopPropagation()}>

      {/* 顶部：百分比输入框 */}
      <div className="zm-top">
        <input className="zm-input tabular-nums" value={text}
               inputMode="decimal"
               onChange={(e) => setText(e.target.value)}
               onBlur={commit}
               onKeyDown={(e) => {
                 if (e.key === 'Enter') { e.preventDefault(); commit(); onClose() }
                 if (e.key === 'Escape') { e.stopPropagation(); onClose() }
               }} />
        <span className="zm-pct">%</span>
      </div>

      <div className="zm-sep" />

      {/* 放大 / 缩小 / 适合屏幕 */}
      <div className="zm-rows">
        <button className="zm-row" onClick={() => { step(1.2); }}>
          <span>放大</span>
          <span className="zm-kbd"><Plus size={11} /><i>⌘</i><i>+</i></span>
        </button>
        <button className="zm-row" onClick={() => { step(1 / 1.2); }}>
          <span>缩小</span>
          <span className="zm-kbd"><Minus size={11} /><i>⌘</i><i>-</i></span>
        </button>
        <button className="zm-row" onClick={() => { onFit(); onClose(); }}>
          <span>适合屏幕</span>
          <span className="zm-kbd"><Maximize2 size={11} /><i>⌘</i><i>0</i></span>
        </button>
      </div>

      <div className="zm-sep" />

      {/* 预设档位 */}
      <div className="zm-rows">
        {PRESETS.map((p) => (
          <button key={p} className="zm-row" onClick={() => { onZoom(p / 100); onClose(); }}>
            <span>缩放至 {p}%</span>
            {Math.round(zoom * 100) === p && <span className="zm-now" />}
          </button>
        ))}
      </div>
    </div>,
    document.body,
  )
}