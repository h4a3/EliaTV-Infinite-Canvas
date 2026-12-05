// 用无头 Chrome 打开首页，抓取控制台报错与页面异常。
// 目的：定位白屏的**真实**原因（静态检查全过，说明是运行时问题）。
const { spawn } = require('child_process')
const http = require('http')
const fs = require('fs')
const path = require('path')
const os = require('os')

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PORT = 9222
const URL = process.argv[2] || 'http://127.0.0.1:8100/'
const PROFILE = path.join(os.tmpdir(), 'lbv-probe-profile')

function getJSON(p) {
  return new Promise((res, rej) => {
    http.get({ host: '127.0.0.1', port: PORT, path: p }, (r) => {
      let b = ''
      r.on('data', (d) => (b += d))
      r.on('end', () => { try { res(JSON.parse(b)) } catch (e) { rej(e) } })
    }).on('error', rej)
  })
}

async function main() {
  const proc = spawn(CHROME, [
    '--headless=new',
    `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${PROFILE}`,
    '--no-first-run', '--no-default-browser-check',
    '--disable-gpu', '--window-size=1400,900',
    'about:blank',
  ], { stdio: 'ignore' })

  // 等 DevTools 端口就绪
  let ok = false
  for (let i = 0; i < 40; i++) {
    try { await getJSON('/json/version'); ok = true; break } catch { await new Promise(r => setTimeout(r, 250)) }
  }
  if (!ok) { console.log('❌ Chrome DevTools 未就绪'); proc.kill(); return }

  // 用 WebSocket 直连 CDP
  const WS = require('ws')
  const targets = await getJSON('/json/list')
  const page = targets.find(t => t.type === 'page')
  const ws = new WS(page.webSocketDebuggerUrl, { perMessageDeflate: false, maxPayload: 256 * 1024 * 1024 })
  let id = 0
  const pending = new Map()
  const logs = []

  const send = (method, params) => new Promise((res) => {
    const mid = ++id
    pending.set(mid, res)
    ws.send(JSON.stringify({ id: mid, method, params: params || {} }))
  })

  await new Promise(r => ws.on('open', r))
  ws.on('message', (raw) => {
    let m
    try { m = JSON.parse(raw.toString()) } catch { return }
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m.result); pending.delete(m.id); return }
    if (m.method === 'Runtime.consoleAPICalled') {
      logs.push(`[${m.params.type}] ` + m.params.args.map(a =>
        a.value !== undefined ? String(a.value) : (a.description || a.type)).join(' '))
    }
    if (m.method === 'Runtime.exceptionThrown') {
      const d = m.params.exceptionDetails
      logs.push('[EXCEPTION] ' + (d.exception?.description || d.text) +
        ' @' + (d.url || '') + ':' + d.lineNumber)
    }
    if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error') {
      logs.push('[LOG] ' + m.params.entry.text + ' @' + (m.params.entry.url || ''))
    }
  })

  await send('Runtime.enable')
  await send('Log.enable')
  await send('Page.enable')
  await send('Page.navigate', { url: URL })
  await new Promise(r => setTimeout(r, 5000))

  const rootInfo = await send('Runtime.evaluate', {
    expression: `(() => {
      const r = document.getElementById('root');
      return JSON.stringify({
        rootExists: !!r,
        rootChildCount: r ? r.children.length : -1,
        rootHTMLLen: r ? r.innerHTML.length : -1,
        bodyText: (document.body.innerText || '').slice(0, 300),
      });
    })()`,
    returnByValue: true,
  })
  console.log('=== 页面状态 ===')
  console.log(rootInfo?.result?.value || '(取不到)')

  console.log('\n=== 控制台 / 异常 ===')
  if (!logs.length) console.log('(没有捕获到任何报错)')
  else logs.slice(0, 40).forEach(l => console.log(l))

  // 截图
  try {
    const shot = await send('Page.captureScreenshot', { format: 'png' })
    if (shot?.data) {
      fs.writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe.png', Buffer.from(shot.data, 'base64'))
      console.log('\n截图已存: data/logs/probe.png')
    }
  } catch (e) { console.log('截图失败:', e.message) }

  ws.close(); proc.kill()
}

main().catch(e => { console.error('探针失败:', e.message); process.exit(1) })