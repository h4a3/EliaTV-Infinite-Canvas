import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { applyTheme, initialTheme, resolveTheme } from './store'
import './index.css'

// 渲染前先套用上次选择的主题，避免闪一下
applyTheme(resolveTheme(initialTheme()))

/* 桌面端（Electron）标记：无边框窗口要自绘窗口按钮，
   主界面还得给标题栏让出 32px 高度 —— 统一用 body.is-desktop 控制样式。 */
if ((window as unknown as { eliaDesktop?: { isDesktop?: boolean } }).eliaDesktop?.isDesktop) {
  document.body.classList.add('is-desktop')
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
