// 验证首页在四套主题下都能正常渲染且配色跟随（不再写死深色）。
const { spawn } = require('child_process')
const http = require('http')
const path = require('path')
const os = require('os')

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PORT = 9224
const BASE = process.argv[2] || 'http://127.0.0.1:8100/'
const THEMES = ['light', 'dark', 'libtv', 'oii']

const getJSON = (p) => new Promise((res, rej) => {
  http.get({ host: '127.0.0.1', port: PORT, path: p }, (r) => {
    let b = ''; r.on('data', d => b += d)
    r.on('end', () => { try { res(JSON.parse(b)) } catch (e) { rej(e) } })
  }).on('error', rej)
})

async function main() {
  const proc = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${path.join(os.tmpdir(), 'theme-probe')}`, '--no-first-run',
    '--disable-gpu', '--window-size=1400,900', 'about:blank'], { stdio: 'ignore' })
  for (let i = 0; i < 40; i++) {
    try { await getJSON('/json/version'); break } catch { await new Promise(r => setTimeout(r, 250)) }
  }
  const WS = require('ws')
  const page = (await getJSON('/json/list')).find(t => t.type === 'page')
  const ws = new WS(page.webSocketDebuggerUrl, { perMessageDeflate: false, maxPayload: 256e6 })
  let id = 0; const pending = new Map(); const errs = []
  const send = (m, p) => new Promise(r => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method: m, params: p || {} })) })
  await new Promise(r => ws.on('open', r))
  ws.on('message', raw => {
    let m; try { m = JSON.parse(raw.toString()) } catch { return }
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m.result); pending.delete(m.id); return }
    if (m.method === 'Runtime.exceptionThrown') errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text)
  })
  await send('Runtime.enable'); await send('Page.enable')

  for (const th of THEMES) {
    await send('Page.navigate', { url: `${BASE}?t=${th}` })
    await new Promise(r => setTimeout(r, 2500))
    await send('Runtime.evaluate', { expression: `document.documentElement.dataset.theme='${th}'` })
    await new Promise(r => setTimeout(r, 700))
    const r = await send('Runtime.evaluate', {
      expression: `(() => {
        const cs = getComputedStyle(document.querySelector('.lbv'));
        const side = getComputedStyle(document.querySelector('.lbv-side'));
        const card = getComputedStyle(document.querySelector('.lbv-pcard'));
        return JSON.stringify({ theme: document.documentElement.dataset.theme,
          page: cs.backgroundColor, side: side.backgroundColor,
          card: card.backgroundColor, cards: document.querySelectorAll('.lbv-pcard').length,
          text: (document.querySelector('.lbv-pcard-info b')||{}).textContent||'' });
      })()`, returnByValue: true })
    console.log(r?.result?.value)
  }
  console.log(errs.length ? '❌ 异常: ' + errs[0] : '✅ 四套主题全部无异常')
  ws.close(); proc.kill()
}
main().catch(e => { console.error('失败:', e.message); process.exit(1) })