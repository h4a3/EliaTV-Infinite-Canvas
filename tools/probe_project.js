// 点左栏「项目」，验证全部项目页是否正常渲染。
const { spawn } = require('child_process')
const http = require('http')
const path = require('path')
const os = require('os')

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PORT = 9225
const URL = process.argv[2] || 'http://127.0.0.1:8100/'
const getJSON = (p) => new Promise((res, rej) => {
  http.get({ host: '127.0.0.1', port: PORT, path: p }, (r) => {
    let b = ''; r.on('data', d => b += d)
    r.on('end', () => { try { res(JSON.parse(b)) } catch (e) { rej(e) } })
  }).on('error', rej)
})

async function main() {
  const proc = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${path.join(os.tmpdir(), 'proj-probe')}`, '--no-first-run',
    '--disable-gpu', '--window-size=1500,1000', 'about:blank'], { stdio: 'ignore' })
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
  await send('Page.navigate', { url: URL })
  await new Promise(r => setTimeout(r, 3500))

  const click = await send('Runtime.evaluate', {
    expression: `(() => {
      const b = [...document.querySelectorAll('.lbv-nav-item')]
        .find(x => x.innerText.trim() === '项目');
      if (!b) return 'NOT_FOUND';
      b.click(); return 'CLICKED';
    })()`, returnByValue: true })
  console.log('点击「项目」:', click?.result?.value)
  await new Promise(r => setTimeout(r, 1500))

  const st = await send('Runtime.evaluate', {
    expression: `(() => JSON.stringify({
      title: (document.querySelector('.lbv-proj-head h1')||{}).textContent || '',
      cards: document.querySelectorAll('.lbv-proj-card').length,
      hasCreate: !!document.querySelector('.lbv-proj-card.is-create'),
      hasSearch: !!document.querySelector('.lbv-proj-head .lbv-search'),
      cols: getComputedStyle(document.querySelector('.lbv-proj-grid')||document.body).gridTemplateColumns.split(' ').length,
      sample: [...document.querySelectorAll('.lbv-proj-card b')].slice(0,3).map(x=>x.textContent),
    }))()`, returnByValue: true })
  console.log('项目页状态:', st?.result?.value)

  const shot = await send('Page.captureScreenshot', { format: 'png' })
  if (shot?.data) {
    require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_project.png', Buffer.from(shot.data, 'base64'))
    console.log('截图: data/logs/probe_project.png')
  }
  console.log(errs.length ? '❌ 异常: ' + errs[0].slice(0, 200) : '✅ 无异常')
  ws.close(); proc.kill()
}
main().catch(e => { console.error('失败:', e.message); process.exit(1) })