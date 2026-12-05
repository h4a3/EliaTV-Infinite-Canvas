// 通用确认弹窗（对齐 LibTV 截图，用户 2026-10-18）。
//
// 为什么要它：浏览器原生 `confirm()` 无法定制 —— 样式是系统级的、
// 文案带地址栏「127.0.0.1:8100 显示」、按钮顺序还是「确定 / 取消」
// （与 LibTV 的「取消 / 确认」相反）。凡是**不可逆操作**（删除项目、
// 清空画布、撤销）都该走这里。
//
// 形态：居中深色卡片 + 标题 + 说明 + 右下「取消 / 确认」两个按钮。
// ⚠️ 危险操作的主按钮用**浅色实心**（截图里「确认」是白底黑字），
//    在深色背景上比红色更醒目，也和 LibTV 保持一致。
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

export interface ConfirmOptions {
  /** 标题，如「删除项目」 */
  title: string
  /** 正文说明，会告诉用户后果（不可逆操作务必写清楚） */
  message: string
  /** 取消按钮文案，默认「取消」 */
  cancelText?: string
  /** 确认按钮文案，默认「确认」 */
  okText?: string
  /** ⚠️ 第三个按钮（如「最小化到托盘」）。给了就会出现，按钮顺序：取消 → 它 → 确认 */
  altText?: string
  /** 输入模式：显示一个文本框，确认时把输入值回传（用于「重命名」这类操作）。
   *  ⚠️ 原生 `prompt()` 也不能定制（标题栏带地址栏、样式是系统级的），
   *    所以重命名走这里 —— 用同一套弹窗皮肤。 */
  input?: {
    /** 输入框初值 */
    defaultValue?: string
    /** 输入框占位符 */
    placeholder?: string
  }
}

export default function ConfirmDialog(
  { opts, onCancel, onConfirm, onAlt }:
  {
    opts: ConfirmOptions | null
    onCancel: () => void
    /** 确认回调。输入模式下会带上输入框的值。 */
    onConfirm: (value?: string) => void
    /** 第三个按钮的回调（opts.altText 存在时才可能触发） */
    onAlt?: () => void
  },
) {
  const okRef = useRef<HTMLButtonElement | null>(null)
  const inputRef = useRef<HTMLInputElement | null>(null)
  /** 输入模式下的当前输入值 */
  const [val, setVal] = useState('')

  /* 点遮罩 / Esc = 取消。
     ⚠️ 遮罩用 mousedown 还是 click 都可以（这里不是锚点按钮场景，
        不存在「两个开关互相打架」的问题）。 */
  useEffect(() => {
    if (!opts) return
    okRef.current?.focus()
    // 输入模式：焦点给输入框（用户要直接打字），并把初值填进去
    if (opts.input) {
      setVal(opts.input.defaultValue || '')
      // 等一帧，输入框已挂载
      requestAnimationFrame(() => {
        inputRef.current?.focus()
        inputRef.current?.select()
      })
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onCancel() }
      // 输入模式下回车 = 确认（跟原生 prompt 一致）
      if (e.key === 'Enter' && opts.input) { e.preventDefault(); onConfirm(val) }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [opts, onCancel, onConfirm])

  if (!opts) return null

  return createPortal(
    /* ⚠️ portal 到 body：主界面（CanvasList）没有 transform 祖先，
       但统一 portal 可以保证这个弹窗在任何页面（列表 / 编辑器）都能用。 */
    <div className="cd-mask"
         onMouseDown={(e) => { if (e.target === e.currentTarget) onCancel() }}>
      <div className="cd-card" role="alertdialog" aria-modal="true" aria-label={opts.title}
           onMouseDown={(e) => e.stopPropagation()}>
        <h3 className="cd-title">{opts.title}</h3>
        <p className="cd-msg">{opts.message}</p>
        {opts.input && (
          <input ref={inputRef} className="cd-input" value={val}
                 placeholder={opts.input.placeholder}
                 onChange={(e) => setVal(e.target.value)}
                 onMouseDown={(e) => e.stopPropagation()} />
        )}
        <div className="cd-actions">
          <button className="cd-btn" onClick={onCancel}>{opts.cancelText || '取消'}</button>
          {opts.altText && (
            <button className="cd-btn" onClick={() => onAlt?.()}>{opts.altText}</button>
          )}
          <button ref={okRef} className="cd-btn cd-btn-primary"
                  onClick={() => onConfirm(opts.input ? val : undefined)}>
            {opts.okText || '确认'}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
