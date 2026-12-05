// EliaTV 桌面端主进程
//
// 目标：**双击图标就能用，界面上不出现任何命令行/控制台窗口**。
// 做法：
//   ① 用 .venv/Scripts/pythonw.exe 拉起本地后端（pythonw 本身就没有控制台）
//      + spawn 的 windowsHide:true，双保险
//   ② BrowserWindow 先 show:false，等 ready-to-show 再 show —— 避免白屏闪烁
//   ③ 菜单栏隐藏（autoHideMenuBar），快捷键照常可用
//   ④ 关闭时把后端进程一起收掉
const { app, BrowserWindow, Menu, shell, dialog, ipcMain, Tray, nativeImage, clipboard } = require('electron')
const fsx = require('fs')
const { spawn } = require('child_process')
const path = require('path')
const http = require('http')
const fs = require('fs')
const net = require('net')

const HOST = '127.0.0.1'
const PORT = 8100
const APP_URL = `http://${HOST}:${PORT}/`

const IS_PACKAGED = app.isPackaged

/** 找一个「项目根」：含 backend/app.py 的目录。
 *  为什么要探测：桌面端本质是这个工作台的启动器 —— Python 环境（.venv）和
 *  数据目录都在项目里。`.venv` 又被 .gitignore 排除、打不进安装包，
 *  所以运行时优先用项目目录里的 .venv。 */
function findProjectDir() {
  const cands = []
  if (process.env.ELIA_PROJECT_DIR) cands.push(process.env.ELIA_PROJECT_DIR)
  if (IS_PACKAGED) {
    // 从 exe 所在目录**逐级向上**找（安装目录 / 便携目录 / 项目内打包都可能差几层）
    let dir = path.dirname(app.getPath('exe'))
    for (let i = 0; i < 5 && dir; i++) {
      cands.push(dir)
      const up = path.dirname(dir)
      if (up === dir) break
      dir = up
    }
    cands.push(path.join(process.resourcesPath, 'app'))   // 打包内副本兜底
  }
  cands.push(path.resolve(__dirname, '..', '..'))     // 开发：仓库根
  cands.push(process.cwd())
  for (const c of cands) {
    try {
      if (c && fs.existsSync(path.join(c, 'backend', 'app.py'))) return c
    } catch { /* ignore */ }
  }
  // 兜底：打包内的副本（有 backend/frontend，但没有 .venv）
  return path.join(process.resourcesPath, 'app')
}

// 打包后：优先项目目录（有 .venv / 数据），兜底 resources/app；开发时：仓库根
const ROOT = IS_PACKAGED ? findProjectDir() : path.resolve(__dirname, '..', '..')

let win = null
let backend = null
let quitting = false          // 真正退出时置位，避免 close 拦截自己

/* 主进程日志：Electron 是 GUI 程序，stdout 看不到东西，
   所以写文件（data/logs/electron-main.log），出问题时用户能直接看。 */
let LOG_FILE = ''
function log(...args) {
  const line = `[${new Date().toISOString()}] ${args.join(' ')}\n`
  if (!LOG_FILE) {
    // 优先写项目/安装目录下的 data/logs（开发时最顺手）；不可写就退到用户数据目录
    const cands = [
      path.join(ROOT, 'data', 'logs'),
      path.join(app.getPath('userData'), 'logs'),
    ]
    for (const dir of cands) {
      try {
        fsx.mkdirSync(dir, { recursive: true })
        const f = path.join(dir, 'electron-main.log')
        fsx.appendFileSync(f, line)
        LOG_FILE = f
        break
      } catch { /* try next */ }
    }
  } else {
    try { fsx.appendFileSync(LOG_FILE, line) } catch { /* ignore */ }
  }
  process.stdout.write(line)
}

/** 端口是否已被占用（说明后端已在跑，直接复用，别再起一个） */
function portAlive() {
  return new Promise((resolve) => {
    const sock = net.connect({ host: HOST, port: PORT })
    sock.on('connect', () => { sock.destroy(); resolve(true) })
    sock.on('error', () => resolve(false))
    setTimeout(() => { sock.destroy(); resolve(false) }, 1200)
  })
}

/** 轮询后端就绪 */
async function waitBackend(timeoutMs = 90000) {
  const t0 = Date.now()
  while (Date.now() - t0 < timeoutMs) {
    const ok = await new Promise((resolve) => {
      const req = http.get(`http://${HOST}:${PORT}/api/version`, (res) => { res.resume(); resolve(res.statusCode === 200) })
      req.on('error', () => resolve(false))
      req.setTimeout(1200, () => { req.destroy(); resolve(false) })
    })
    if (ok) return true
    await new Promise((r) => setTimeout(r, 700))
  }
  return false
}

/** 数据目录：项目下的 data 若可写就用它（保留用户现有数据），否则用用户数据目录 */
function pickDataDir() {
  const local = path.join(ROOT, 'data')
  try {
    fs.mkdirSync(local, { recursive: true })
    fs.accessSync(local, fs.constants.W_OK)
    return local
  } catch { /* 只读 → 走用户目录 */ }
  const userDir = path.join(app.getPath('userData'), 'data')
  fs.mkdirSync(userDir, { recursive: true })
  return userDir
}

/** 启动本地后端（无控制台窗口） */
function startBackend(dataDir) {
  const win_py = path.join(ROOT, '.venv', 'Scripts', 'pythonw.exe')
  const posix_py = path.join(ROOT, '.venv', 'bin', 'pythonw')
  const exe = fs.existsSync(win_py) ? win_py
    : fs.existsSync(posix_py) ? posix_py
      : (process.env.ELIA_PYTHON || 'python')
  // 日志落到 data/logs/electron-backend.log（pythonw 没有控制台，只能落文件）
  let stdio = ['ignore', 'ignore', 'ignore']
  try {
    const logDir = path.join(dataDir, 'logs')
    fs.mkdirSync(logDir, { recursive: true })
    const fd = fs.openSync(path.join(logDir, 'electron-backend.log'), 'a')
    stdio = ['ignore', fd, fd]
  } catch { /* ignore */ }

  log('Python:', exe)
  backend = spawn(exe, ['-m', 'backend.app'], {
    cwd: ROOT,
    windowsHide: true,       // 不弹黑框
    stdio,
    env: { ...process.env, PYTHONIOENCODING: 'utf-8', ELIA_DATA_DIR: dataDir },
  })
  backend.on('error', (e) => {
    dialog.showErrorBox('EliaTV', `后端启动失败：${e.message}\n请确认已安装依赖（.venv）或设置 ELIA_PYTHON。`)
  })
  backend.on('exit', (code) => {
    log('后端退出，code =', code)
    backend = null
    if (!quitting && code !== 0 && win && !win.isDestroyed()) {
      dialog.showErrorBox('EliaTV', `后端进程已退出（code ${code}）。\n日志：${path.join(dataDir, 'logs', 'electron-backend.log')}`)
    }
  })
}

/* ── 托盘 & 关闭行为 ──────────────────────────────────────────────
   用户 2026-10-25：「关闭的时候提示最小化或者直接关闭，可以在设置设置」
   · 行为由后端 settings 的 desktop.close_behavior 决定：
       ask  = 每次弹原生对话框问（默认）
       tray = 直接最小化到托盘
       quit = 直接退出
*/
let tray = null
let closeBehavior = 'ask'

function iconPath() {
  const p = IS_PACKAGED
    ? path.join(process.resourcesPath, 'app', 'assets', 'logo', 'elia.ico')
    : path.join(ROOT, 'assets', 'logo', 'elia.ico')
  try { return fs.existsSync(p) ? p : undefined } catch { return undefined }
}

/** 读后端设置里的关闭行为 */
function fetchCloseBehavior() {
  return new Promise((resolve) => {
    const req = http.get(`http://${HOST}:${PORT}/api/settings`, (res) => {
      let b = ''
      res.on('data', (d) => { b += d })
      res.on('end', () => {
        try {
          const j = JSON.parse(b)
          const v = j?.desktop?.close_behavior
          resolve(['ask', 'tray', 'quit'].includes(v) ? v : 'ask')
        } catch { resolve('ask') }
      })
    })
    req.on('error', () => resolve('ask'))
    req.setTimeout(3000, () => { req.destroy(); resolve('ask') })
  })
}

function createTray() {
  try {
    const img = nativeImage.createFromPath(iconPath() || '')
    if (img.isEmpty()) return
    tray = new Tray(img)
    tray.setToolTip('EliaTV · AI 无限画布工作台')
    const menu = Menu.buildFromTemplate([
      { label: '显示主界面', click: () => showMainWindow() },
      { type: 'separator' },
      { label: '退出 EliaTV', click: () => { quitting = true; app.quit() } },
    ])
    tray.setContextMenu(menu)
    tray.on('click', () => showMainWindow())
  } catch (e) {
    log('托盘创建失败:', e && e.message)
  }
}

function showMainWindow() {
  if (!win || win.isDestroyed()) { createWindow(); return }
  if (win.isMinimized()) win.restore()
  win.show()
  win.focus()
}

/** 真正的关闭（绕过拦截） */
function reallyClose() {
  log('关闭窗口 → 直接退出')
  quitting = true
  if (win && !win.isDestroyed()) win.close()
}

/** 让渲染进程先保存画布，等它回 ack（最多 6 秒，超时就直接关，不卡住用户） */
function requestFrontendSave() {
  return new Promise((resolve) => {
    if (!win || win.isDestroyed() || !win.webContents) return resolve(false)
    let done = false
    const finish = (ok) => { if (!done) { done = true; clearTimeout(timer); resolve(ok) } }
    const timer = setTimeout(() => { log('⚠️ 等待保存超时（4s）'); finish(false) }, 4000)
    ipcMain.once('win:before-close-ack', () => finish(true))
    try { win.webContents.send('win:before-close') } catch { finish(false) }
  })
}

/** 关闭按钮点了：先保存画布，再按设置决定「最小化到托盘 / 退出 / 先问」 */
async function handleCloseRequest() {
  const behavior = await fetchCloseBehavior()
  closeBehavior = behavior
  log('关闭请求，当前行为 =', behavior)
  // ⚠️ 无论选哪种，**都要先保存画布**（用户 2026-10-25：「关闭过后是彻底关闭同时保存画布」）
  const saved = await requestFrontendSave()
  log('画布保存:', saved ? '已完成' : '未确认（超时或失败）')
  if (behavior === 'quit') { reallyClose(); return }
  if (behavior === 'tray') { hideToTray(); return }
  // ask：让**前端**弹应用内确认框（用户 2026-10-25：原生 dialog 是 Windows 白底系统样式，
  //      要换成项目自己的深色卡片风格，和「删除节点」那个弹窗一致）
  const choice = await askCloseInRenderer()
  log('用户选择：', choice)
  if (choice === 'tray') hideToTray()
  else if (choice === 'quit') reallyClose()
  // cancel：什么都不做
}

/** 让渲染进程弹确认框，等它回传选择（超时 60 秒按「取消」处理） */
function askCloseInRenderer() {
  return new Promise((resolve) => {
    if (!win || win.isDestroyed() || !win.webContents) return resolve('cancel')
    let done = false
    const finish = (v) => { if (!done) { done = true; clearTimeout(timer); resolve(v) } }
    const timer = setTimeout(() => { log('⚠️ 等待关闭选择超时'); finish('cancel') }, 60000)
    ipcMain.once('win:close-choice', (_e, v) => finish(v))
    try { win.webContents.send('win:ask-close') } catch { finish('cancel') }
  })
}

function hideToTray() {
  if (!win || win.isDestroyed()) return
  log('关闭窗口 → 最小化到托盘')
  win.hide()
  if (!tray) createTray()
  if (process.platform === 'win32' && tray) {
    try {
      tray.displayBalloon({
        title: 'EliaTV',
        content: '已最小化到系统托盘，双击图标可重新打开。',
        iconType: 'info',
      })
    } catch { /* ignore */ }
  }
}

/* ── 窗口控制（前端自绘的右上角三个按钮通过 IPC 调这里）── */
function bindWindowControls() {
  ipcMain.on('win:minimize', () => { if (win && !win.isDestroyed()) win.minimize() })
  ipcMain.on('win:toggle-maximize', () => {
    if (!win || win.isDestroyed()) return
    win.isMaximized() ? win.unmaximize() : win.maximize()
  })
  ipcMain.on('win:close', () => { if (win && !win.isDestroyed()) win.close() })
  /* 剪贴板（给输入框右键菜单用）：preload 在 sandbox 里拿不到 clipboard 模块，
     统一转到主进程来读写，渲染进程不用关心权限。 */
  ipcMain.on('clip:read', (e) => {
    try { e.returnValue = clipboard.readText() } catch { e.returnValue = '' }
  })
  ipcMain.on('clip:write', (_e, text) => {
    try { clipboard.writeText(String(text ?? '')) } catch (err) { log('写剪贴板失败:', err && err.message) }
  })

  ipcMain.handle('win:is-maximized', () => !!(win && !win.isDestroyed() && win.isMaximized()))
  // 前端点关闭按钮 → 走「最小化/退出」的询问逻辑
  ipcMain.on('win:request-close', () => { handleCloseRequest() })
  // 设置里改了关闭行为 → 主进程立即生效
  ipcMain.on('win:set-close-behavior', (_e, v) => {
    if (['ask', 'tray', 'quit'].includes(v)) { closeBehavior = v; log('关闭行为 =', v) }
  })
}

function createWindow() {
  const iconPath = IS_PACKAGED
    ? path.join(process.resourcesPath, 'app', 'assets', 'logo', 'elia.ico')
    : path.join(ROOT, 'assets', 'logo', 'elia.ico')

  win = new BrowserWindow({
    width: 1480,
    height: 940,
    minWidth: 1080,
    minHeight: 680,
    backgroundColor: '#0b0f14',
    icon: fs.existsSync(iconPath) ? iconPath : undefined,
    show: false,                 // 等 ready-to-show 再显示，避免白屏
    autoHideMenuBar: true,
    /* ⚠️ 无边框 + 自己去画窗口按钮（用户 2026-10-25）：
       原生标题栏（带「EliaTV · AI 无限画布工作台」文字 + 系统菜单）整条去掉，
       只在右上角保留 最小化 / 最大化·还原 / 关闭。
       拖动靠前端顶部那条 8px 的 -webkit-app-region: drag 细条。 */
    frame: false,
    titleBarStyle: 'hidden',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      spellcheck: false,
    },
  })

  win.once('ready-to-show', () => {
    log('窗口 ready-to-show，显示窗口')
    win.show()
    if (process.env.ELIA_DEVTOOLS) win.webContents.openDevTools({ mode: 'detach' })
  })

  win.loadURL(APP_URL)
  log('加载地址:', APP_URL)

  // 外链一律用系统浏览器打开，不在应用内开新窗
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url)) shell.openExternal(url)
    return { action: 'deny' }
  })

  const notifyState = () => {
    if (win && !win.isDestroyed()) win.webContents.send('win:state', { maximized: win.isMaximized() })
  }
  win.on('maximize', notifyState)
  win.on('unmaximize', notifyState)
  win.on('enter-full-screen', notifyState)
  win.on('leave-full-screen', notifyState)

  // 拦截「关窗」：按设置决定隐藏到托盘还是退出
  win.on('close', (e) => {
    if (quitting) return
    e.preventDefault()
    handleCloseRequest()
  })

  win.on('closed', () => { win = null })
}

/** 单实例：再点图标时聚焦已有窗口 */
const gotLock = app.requestSingleInstanceLock()
if (!gotLock) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (win) { if (win.isMinimized()) win.restore(); win.focus() }
  })

  app.whenReady().then(async () => {
    Menu.setApplicationMenu(null)   // 去掉菜单栏，界面更干净
    bindWindowControls()

    const dataDir = pickDataDir()
    log('项目根:', ROOT)
    log('数据目录:', dataDir)
    const already = await portAlive()
    log('后端已在运行？', already ? '是（复用）' : '否（自己起）')
    if (!already) startBackend(dataDir)

    const ok = await waitBackend()
    log('后端就绪：', ok)
    if (!ok) {
      dialog.showErrorBox('EliaTV', '本地服务启动超时（90 秒）。\n请检查端口 8100 是否被占用，或查看 data/logs/electron-backend.log。')
      app.quit()
      return
    }
    /* 允许渲染进程用剪贴板（navigator.clipboard 的 readText 需要这个权限）。
       前端的输入框右键菜单优先走 preload 的 Electron clipboard，
       这里是双保险：浏览器 API 也不被拒。 */
    try {
      const { session } = require('electron')
      session.defaultSession.setPermissionRequestHandler((_wc, permission, cb) => {
        cb(['clipboard-read', 'clipboard-sanitized-write', 'clipboard-write'].includes(permission))
      })
    } catch (e) { log('设置剪贴板权限失败:', e && e.message) }

    createWindow()
    closeBehavior = await fetchCloseBehavior()
    log('关闭行为 =', closeBehavior)
    createTray()

    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow()
    })
  })

  app.on('window-all-closed', () => { app.quit() })

  app.on('before-quit', () => {
    quitting = true
    if (tray) { try { tray.destroy() } catch { /* ignore */ } tray = null }
    if (backend && !backend.killed) { try { backend.kill() } catch { /* ignore */ } }
  })
}
