// 预加载：只暴露必要的信息，渲染进程不开 node 权限
const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('eliaDesktop', {
  isDesktop: true,
  version: process.env.ELIA_VERSION || '1.0.0',
  platform: process.platform,
  /* 剪贴板：走 electron 的 clipboard 模块，**不要用 navigator.clipboard**
     ——在 Electron 里 readText() 需要 clipboard-read 权限、默认被拒，
       写进 catch 就是「点了粘贴没反应」（用户 2026-10-27 反馈）。
     ⚠️ 必须走 IPC：preload 是 sandbox 化的（contextIsolation + 默认 sandbox），
       里面 `require('electron').clipboard` 是 undefined，直接调用会报
       "Cannot read properties of undefined"。
       用 sendSync 拿同步返回值（剪贴板读写本来就是同步的）。 */
  clipboard: {
    readText: () => ipcRenderer.sendSync('clip:read'),
    writeText: (t) => ipcRenderer.send('clip:write', String(t ?? '')),
  },

  /* 窗口控制：原生标题栏已去掉（frame:false），按钮由前端自己画 */
  win: {
    minimize: () => ipcRenderer.send('win:minimize'),
    toggleMaximize: () => ipcRenderer.send('win:toggle-maximize'),
    close: () => ipcRenderer.send('win:close'),
    /** 点关闭按钮：主进程按设置决定「最小化到托盘 / 直接退出 / 先问」 */
    requestClose: () => ipcRenderer.send('win:request-close'),
    setCloseBehavior: (v) => ipcRenderer.send('win:set-close-behavior', v),
    /** 主进程要关窗了 → 先让渲染进程保存画布，保存完回 ack */
    onBeforeClose: (cb) => {
      const h = () => cb()
      ipcRenderer.on('win:before-close', h)
      return () => ipcRenderer.removeListener('win:before-close', h)
    },
    ackBeforeClose: () => ipcRenderer.send('win:before-close-ack'),
    /** 主进程问「最小化到托盘 / 直接退出」→ 前端弹**应用内**确认框 */
    onAskClose: (cb) => {
      const h = () => cb()
      ipcRenderer.on('win:ask-close', h)
      return () => ipcRenderer.removeListener('win:ask-close', h)
    },
    /** 前端回传用户的选择：'tray' | 'quit' | 'cancel' */
    closeChoice: (v) => ipcRenderer.send('win:close-choice', v),
    isMaximized: () => ipcRenderer.invoke('win:is-maximized'),
    onState: (cb) => {
      const h = (_e, s) => cb(s)
      ipcRenderer.on('win:state', h)
      return () => ipcRenderer.removeListener('win:state', h)
    },
  },
})
