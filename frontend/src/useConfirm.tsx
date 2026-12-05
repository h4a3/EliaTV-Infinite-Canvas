// 删除确认的 React 接线（配合 ConfirmDialog 使用）。
//
// 为什么做这个 hook：`ConfirmDialog` 本身只管「长什么样」，每个调用方还要
// 自己写 ①一个 state ②setConfirm 的包装 ③在 JSX 里渲染 + 处理 onConfirm。
// 五处删除按钮各写一遍样板很容易漏（尤其是 `onConfirm` 里忘了 await onOk，
// 弹窗先关了但请求还没发出去）。这里收拢成一次接线。
//
// 用法：
//   const confirm = useConfirm()
//   const del = () => confirm({
//     title: '删除项目',
//     message: '删除后无法恢复。',
//     onOk: async () => { await api.del(...) },
//   })
//   ...
//   return <>…{confirm.dialog()}</>
import { useCallback, useState, type ReactNode } from 'react'
import ConfirmDialog, { type ConfirmOptions } from './components/ConfirmDialog'

export interface ConfirmRequest extends ConfirmOptions {
  /** 第三个按钮的回调（配 altText 用） */
  onAlt?: () => void
  /** 点「确认」后执行。弹窗会先关闭再执行，所以这里抛错也不会卡住界面。
   *  ⚠️ 输入模式下会收到**输入框的值**（string），普通模式不带参数。 */
  onOk: (value?: string) => Promise<unknown> | unknown
}

export function useConfirm() {
  const [req, setReq] = useState<ConfirmRequest | null>(null)

  /** 打开确认弹窗。返回 void —— 「确定要不要删」由用户在弹窗里决定。 */
  const confirm = useCallback((r: ConfirmRequest) => setReq(r), [])

  const cancel = useCallback(() => setReq(null), [])

  /** 第三个按钮（altText）的回调：先关弹窗再执行 */
  const alt = useCallback(() => {
    const fn = req?.onAlt
    setReq(null)
    void fn?.()
  }, [req])

  /* ⚠️ 先关弹窗、再执行 onOk：
     · 用户点确认后立刻看到界面响应，不用等网络；
     · onOk 抛错也不会把界面卡在「删不掉」的弹窗里（错误由 onOk 自己处理）。
     ⚠️ 要 await onOk 的返回值吗？**不要** —— ConfirmDialog 的 onConfirm 是
        同步回调，await 它只会引入一个没人用的 Promise。错误处理留给 onOk。 */
  /* ⚠️ 必须把**输入值**透传给 onOk —— 输入模式（重命名）靠它拿到新名字。
     漏了这个参数时 onOk 收到 undefined → 改名请求发的是空名字 → 界面没反应。 */
  const ok = useCallback((value?: string) => {
    const fn = req?.onOk
    setReq(null)
    void fn?.(value)
  }, [req])

  /** 放进 JSX 里渲染；可以放任意层级（内部是 portal）。 */
  const dialog = useCallback(
    (): ReactNode => (
      <ConfirmDialog
        opts={req ? { title: req.title, message: req.message,
                      cancelText: req.cancelText, okText: req.okText, altText: req.altText,
                      // ⚠️ `input` 必须透传 —— 漏了它「重命名」弹窗就没有输入框
                      input: req.input } : null}
        onCancel={cancel}
        onConfirm={ok}
        onAlt={alt}
      />
    ),
    [req, cancel, ok],
  )

  return { confirm, dialog, cancel }
}
