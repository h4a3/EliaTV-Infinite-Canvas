import { useEffect, useState } from 'react'
import { ReactFlowProvider } from '@xyflow/react'
import CanvasList from './pages/CanvasList'
import Editor from './pages/Editor'
import SettingsModal from './components/SettingsModal'
import ErrorBoundary from './components/ErrorBoundary'
import { useApp, ensureCustomModelsCache } from './store'

function currentCanvasId(): string | null {
  const m = window.location.hash.match(/^#\/c\/([a-z0-9]+)/)
  return m ? m[1] : null
}

import EditContextMenuHost from './components/EditContextMenu'

export default function App() {
  /* ⚠️ 启动时把「外接模型」列表拉一次写进本地缓存 ——
     否则节点底栏在没打开过设置面板时只能拿到 custom:<id>，
     显示成「乱码」（用户 2026-10-21 报障）。 */
  useEffect(() => { ensureCustomModelsCache() }, [])

  // 跟随系统配色：Windows 切换深色模式时立即生效
  const theme = useApp((st) => st.theme)
  useEffect(() => {
    if (theme !== 'system') return
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const on = () => { document.documentElement.dataset.theme = mq.matches ? 'dark' : 'light' }
    on()
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [theme])

  const [canvasId, setCanvasId] = useState<string | null>(currentCanvasId())

  useEffect(() => {
    const onHash = () => setCanvasId(currentCanvasId())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  return (
    <ReactFlowProvider>
      {/* 页面级错误边界：出错时显示真实错误，而不是整页白屏 */}
      <ErrorBoundary label={canvasId ? '画布编辑器' : '首页'}>
        {canvasId ? <Editor canvasId={canvasId} key={canvasId} /> : <CanvasList />}
      </ErrorBoundary>
      {/* 设置弹窗挂在全局：主界面（画布列表）与画布编辑器里都能打开 */}
      <SettingsModal />
      {/* 输入框右键菜单挂在全局：捕获阶段拦下所有 input/textarea/contenteditable 的
          右键（用户 2026-10-18）——React Flow 会在节点层接管 contextmenu，
          挂在具体元素上的处理器收不到，这里一处覆盖全部输入控件。 */}
      <EditContextMenuHost />
    </ReactFlowProvider>
  )
}
