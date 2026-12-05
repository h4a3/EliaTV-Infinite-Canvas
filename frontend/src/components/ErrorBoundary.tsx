import { Component, type ErrorInfo, type ReactNode } from 'react'

/**
 * 页面级错误边界。
 *
 * 之前 CanvasList 一旦运行时抛错（比如某个图标名写错、某个 API 返回结构异常），
 * 整个应用直接白屏，用户什么都看不到 —— 排查时只能反复猜。
 * 这里把错误**显示出来**，并给出「回到首页 / 看详情」的入口。
 */
export default class ErrorBoundary extends Component<
  { children: ReactNode; label?: string },
  { error: Error | null; info: string }
> {
  state = { error: null as Error | null, info: '' }

  static getDerivedStateFromError(error: Error) {
    return { error, info: '' }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // 同时打到控制台，方便浏览器里看完整堆栈
    console.error('[ErrorBoundary]', this.props.label || '', error, info)
    this.setState({ error, info: (info.componentStack || '').slice(0, 1200) })
  }

  render() {
    const { error, info } = this.state
    if (!error) return this.props.children
    return (
      <div style={{
        minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center',
        padding: 32, background: '#0a0a0c', color: '#e8e8ea',
        fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif',
      }}>
        <div style={{ maxWidth: 760, width: '100%' }}>
          <div style={{
            padding: '14px 18px', borderRadius: 12,
            border: '1px solid #5a2020', background: '#1a1012',
          }}>
            <div style={{ fontSize: 15, fontWeight: 600, marginBottom: 6 }}>
              页面出错了{this.props.label ? `（${this.props.label}）` : ''}
            </div>
            <div style={{
              fontSize: 12, lineHeight: 1.7, color: '#ff9a8f',
              fontFamily: 'ui-monospace, Consolas, monospace',
              wordBreak: 'break-all',
            }}>
              {error.message || String(error)}
            </div>
            {info && (
              <details style={{ marginTop: 10 }}>
                <summary style={{ fontSize: 11, color: '#8a8a96', cursor: 'pointer' }}>
                  组件堆栈
                </summary>
                <pre style={{
                  marginTop: 6, fontSize: 10.5, lineHeight: 1.6, color: '#8a8a96',
                  whiteSpace: 'pre-wrap', wordBreak: 'break-all', maxHeight: 240, overflow: 'auto',
                }}>{info}</pre>
              </details>
            )}
            <div style={{ display: 'flex', gap: 8, marginTop: 14 }}>
              <button
                onClick={() => window.location.reload()}
                style={{
                  padding: '6px 14px', borderRadius: 8, border: 'none', cursor: 'pointer',
                  background: '#fff', color: '#111', fontSize: 12,
                }}>重新加载</button>
              <button
                onClick={() => window.location.hash = ''}
                style={{
                  padding: '6px 14px', borderRadius: 8, cursor: 'pointer',
                  border: '1px solid #33333b', background: 'transparent',
                  color: '#d8d8de', fontSize: 12,
                }}>回到首页</button>
            </div>
          </div>
        </div>
      </div>
    )
  }
}