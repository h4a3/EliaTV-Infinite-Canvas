// 实测：空画布引导区四个按钮点了是否真的创建节点。
// 每个按钮用一个**独立的新建空画布**，避免前一个创建的节点让引导区消失。
const { spawn } = require('child_process')
const http = require('http')
const path = require('path')
const os = require('os')

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PORT = 9226
const LABELS = ['图片生成', '视频生成', '音频生成', '剧本生成']

const getJSON = (p) => new Promise((res, rej) => {
  http.get({ host: '127.0.0.1', port: PORT, path: p }, (r) => {
    let b = ''
    r.on('data', d => (b += d))
    r.on('end', () => { try { res(JSON.parse(b)) } catch (e) { rej(e) } })
  }).on('error', rej)
})

function post(pathname, body) {
  return new Promise((res) => {
    const data = JSON.stringify(body)
    const req = http.request({ host: '127.0.0.1', port: 8100, path: pathname, method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data) } },
      r => {
        let b = ''
        r.on('data', d => (b += d))
        r.on('end', () => { try { res(JSON.parse(b)) } catch (e) { res({}) } })
      })
    req.on('error', () => res({}))
    req.write(data)
    req.end()
  })
}

function del(pathname) {
  return new Promise((res) => {
    const req = http.request({ host: '127.0.0.1', port: 8100, path: pathname, method: 'DELETE' },
      r => { r.resume(); r.on('end', res) })
    req.on('error', res)
    req.end()
  })
}

async function main() {
  const proc = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${path.join(os.tmpdir(), 'empty-probe')}`, '--no-first-run',
    '--disable-gpu', '--window-size=1500,1000', 'about:blank'], { stdio: 'ignore' })

  let up = false
  for (let i = 0; i < 40; i++) {
    try { await getJSON('/json/version'); up = true; break }
    catch { await new Promise(r => setTimeout(r, 250)) }
  }
  if (!up) { console.log('❌ Chrome 未就绪'); proc.kill(); return }

  const WS = require('ws')
  const target = (await getJSON('/json/list')).find(t => t.type === 'page')
  const ws = new WS(target.webSocketDebuggerUrl, { perMessageDeflate: false, maxPayload: 256e6 })
  let id = 0
  const pending = new Map()
  const errors = []
  const send = (method, params) => new Promise((r) => {
    const mid = ++id
    pending.set(mid, r)
    ws.send(JSON.stringify({ id: mid, method, params: params || {} }))
  })
  await new Promise(r => ws.on('open', r))
  ws.on('message', raw => {
    let m
    try { m = JSON.parse(raw.toString()) } catch { return }
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m.result); pending.delete(m.id); return }
    if (m.method === 'Runtime.exceptionThrown') {
      errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text)
    }
  })
  await send('Runtime.enable')
  await send('Page.enable')

  const count = async () => {
    const r = await send('Runtime.evaluate', {
      expression: `document.querySelectorAll('.react-flow__node').length`,
      returnByValue: true })
    return Number(r && r.result ? r.result.value : -1)
  }

  for (const label of LABELS) {
    const cv = await post('/api/canvases', { name: '__probe', ratio: '16:9' })
    await send('Page.navigate', { url: `http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}` })
    await new Promise(r => setTimeout(r, 4200))

    const before = await count()
    const clicked = await send('Runtime.evaluate', {
      expression: `(() => {
        const b = [...document.querySelectorAll('button')]
          .find(x => x.innerText.trim() === ${JSON.stringify(label)} && !x.disabled)
        if (!b) return 'NOT_FOUND'
        b.click(); return 'CLICKED'
      })()`, returnByValue: true })
    await new Promise(r => setTimeout(r, 1000))
    const after = await count()

    const pass = after > before
    const how = clicked && clicked.result ? clicked.result.value : '?'
    console.log(`  ${label}: ${how} → ${before} => ${after} ${pass ? '✅' : '❌ 无反应'}`)
    await del(`/api/canvases/${cv.id}`)
  }

  console.log(errors.length ? '❌ 异常: ' + String(errors[0]).slice(0, 160) : '✅ 无异常')
  ws.close()
  proc.kill()
}

main().catch(e => { console.error('失败:', e.message); process.exit(1) })