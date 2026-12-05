import { useEffect, useState } from 'react'
import { Minus, Square, Copy, X } from 'lucide-react'
import { useConfirm } from '../useConfirm'

/**
 * 桌面端（Electron）自绘的窗口控制条。
 *
 * 背景（用户 2026-10-25）：
 *   「上方的功能栏合并进去，只需要保留 最小化 / 放大 / 缩小 / 关闭，
 *     左侧标题不需要加进去」「只在主界面显示窗口按钮，画布里面不需要显示」
 *
 * 做法：
 *   · main.js 里 `frame:false` 去掉了原生标题栏（连同那行窗口标题文字）
 *   · 主界面渲染「顶部拖拽条 + 右上角三个按钮」
 *   · 画布页只渲染拖拽条（很细 8px），不显示按钮 —— 保留拖动窗口的能力
 *   · 浏览器里用（非桌面端）时整个组件不渲染
 */
type EliaDesktop = {
  isDesktop?: boolean
  win?: {
    minimize: () => void
    toggleMaximize: () => void
    close: () => void
    requestClose: () => void
    setCloseBehavior: (v: string) => void
    onAskClose: (cb: () => void) => () => void
    closeChoice: (v: string) => void
    isMaximized: () => Promise<boolean>
    onState: (cb: (s: { maximized: boolean }) => void) => () => void
  }
}

/** @param showControls 是否显示右上角三个按钮（画布页不显示）
 *  @param thin         拖拽条用窄版（画布页用，别占太多画布区域） */
export default function DesktopWindowBar(
  { showControls = true, thin = false }: { showControls?: boolean; thin?: boolean },
) {
  const api = (window as unknown as { eliaDesktop?: EliaDesktop }).eliaDesktop
  const [maximized, setMaximized] = useState(false)

  useEffect(() => {
    if (!api?.win) return
    void api.win.isMaximized().then(setMaximized)
    const off = api.win.onState((s) => setMaximized(!!s.maximized))
    return off
  }, [api])

  /* 主进程问「最小化到托盘 / 直接退出」→ 弹**应用内**深色确认框
     （用户 2026-10-25：不要 Windows 原生白底 dialog，要和「删除节点」那个一致）。
     放在这个组件里，是因为它在主界面和画布页**都会渲染**，
     所以从任意页面触发关闭（点 × 或 Alt+F4）都能弹出来。 */
  const { confirm, dialog } = useConfirm()
  useEffect(() => {
    if (!api?.win?.onAskClose) return
    return api.win.onAskClose(() => {
      confirm({
        title: '关闭 EliaTV',
        message: '要最小化到系统托盘，还是直接退出？\n\n最小化到托盘后 EliaTV 仍在后台运行，可从托盘图标重新打开。',
        cancelText: '取消',
        altText: '最小化到托盘',
        okText: '直接退出',
        onAlt: () => api.win!.closeChoice('tray'),
        onOk: () => api.win!.closeChoice('quit'),
      })
    })
  }, [api])

  if (!api?.isDesktop || !api.win) return null

  return (
    <>
      {/* 拖拽条：无边框窗口靠它拖动（很细，尽量不挡操作） */}
      <div className={`win-drag-strip${thin ? ' is-thin' : ''}`} />

      {/* 关闭询问弹窗（portal 到 body，任何页面都能显示）*/}
      {dialog()}

      {showControls && (
        <div className="win-controls" role="group" aria-label="窗口控制">
          <button className="win-btn" title="最小化" onClick={() => api.win!.minimize()}>
            <Minus size={13} strokeWidth={2} />
          </button>
          <button className="win-btn" title={maximized ? '向下还原' : '最大化'}
                  onClick={() => api.win!.toggleMaximize()}>
            {maximized ? <Copy size={11} strokeWidth={2} /> : <Square size={11} strokeWidth={2} />}
          </button>
          {/* 关闭：交给主进程按设置处理（最小化到托盘 / 直接退出 / 先弹窗问）*/}
          <button className="win-btn is-close" title="关闭" onClick={() => api.win!.requestClose()}>
            <X size={14} strokeWidth={2} />
          </button>
        </div>
      )}
    </>
  )
}
