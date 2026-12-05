// 实测：点「设置」按钮后，设置面板是否真的出现。
const { spawn } = require('child_process')
const http = require('http')
const fs = require('fs')
const path = require('path')
const os = require('os')

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PORT = 9223
const URL = process.argv[2] || 'http://127.0.0.1:8100/'

const getJSON = (p) => new Promise((res, rej) => {
  http.get({ host: '127.0.0.1', port: PORT, path: p }, (r) => {
    let b = ''; r.on('data', d => b += d)
    r.on('end', () => { try { res(JSON.parse(b)) } catch (e) { rej(e) } })
  }).on('error', rej)
})

async function main() {
  const proc = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${path.join(os.tmpdir(), 'set-probe')}`, '--no-first-run',
    '--disable-gpu', '--window-size=1400,900', 'about:blank'], { stdio: 'ignore' })

  let ok = false
  for (let i = 0; i < 40; i++) {
    try { await getJSON('/json/version'); ok = true; break }
    catch { await new Promise(r => setTimeout(r, 250)) }
  }
  if (!ok) { console.log('❌ Chrome 未就绪'); proc.kill(); return }

  const WS = require('ws')
  const page = (await getJSON('/json/list')).find(t => t.type === 'page')
  const ws = new WS(page.webSocketDebuggerUrl, { perMessageDeflate: false, maxPayload: 256e6 })
  let id = 0; const pending = new Map(); const errors = []
  const send = (method, params) => new Promise(res => {
    const mid = ++id; pending.set(mid, res)
    ws.send(JSON.stringify({ id: mid, method, params: params || {} }))
  })
  await new Promise(r => ws.on('open', r))
  ws.on('message', raw => {
    let m; try { m = JSON.parse(raw.toString()) } catch { return }
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m.result); pending.delete(m.id); return }
    if (m.method === 'Runtime.exceptionThrown') {
      errors.push('[EXCEPTION] ' + (m.params.exceptionDetails.exception?.description ||
        m.params.exceptionDetails.text))
    }
  })

  await send('Runtime.enable'); await send('Page.enable')
  await send('Page.navigate', { url: URL })
  await new Promise(r => setTimeout(r, 4000))

  // 找「设置」按钮并点击
  const clicked = await send('Runtime.evaluate', {
    expression: `(() => {
      const btns = [...document.querySelectorAll('button')];
      const b = btns.find(x => (x.innerText || '').trim() === '设置');
      if (!b) return 'NOT_FOUND:' + btns.slice(0,14).map(x=>x.innerText.trim()).join('|');
      b.click();
      return 'CLICKED';
    })()`, returnByValue: true,
  })
  console.log('点击设置按钮:', clicked?.result?.value)
  await new Promise(r => setTimeout(r, 1500))

  // 检查面板是否出现
  const state = await send('Runtime.evaluate', {
    expression: `(() => {
      const t = (document.body.innerText || '');
      // 设置面板的特征文字
      const keys = ['模型与账号', '外观与操作', '豆包账号', '供应商'];
      const hit = keys.filter(k => t.includes(k));
      const dialogs = [...document.querySelectorAll('[class*="modal"],[class*="Modal"],[class*="overlay"],[class*="mask"]')]
        .filter(e => e.offsetHeight > 100).length;
      return JSON.stringify({ hit, dialogs, textLen: t.length, head: t.slice(0, 260) });
    })()`, returnByValue: true,
  })
  console.log('\n=== 点击后页面状态 ===')
  console.log(state?.result?.value)
  if (errors.length) { console.log('\n=== 异常 ==='); errors.forEach(e => console.log(e)) }

  const shot = await send('Page.captureScreenshot', { format: 'png' })
  if (shot?.data) {
    fs.writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_settings.png', Buffer.from(shot.data, 'base64'))
    console.log('\n截图: data/logs/probe_settings.png')
  }
  ws.close(); proc.kill()
}
main().catch(e => { console.error('失败:', e.message); process.exit(1) })