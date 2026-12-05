// 把 assets/logo/elia-mark.svg 渲染成各尺寸 PNG（透明底）
//
// ⚠️ 两个必须做对的地方（用户 2026-10-25 踩过）：
//   ① 截图前 `Emulation.setDefaultBackgroundColorOverride({color:{r:0,g:0,b:0,a:0}})`
//      —— 不设的话 Chrome 会把透明区域**合成成白色**，
//         出来的 PNG 是「白底 + 白 ∞」，exe 图标就变成「白方块 + 黑弧」的错乱图案。
//   ② 等 SVG 真的画出来（getBBox 有内容）再截图 —— 小尺寸容易截到空白。
const { spawn } = require('child_process')
const fs = require('fs')
const path = require('path')
const os = require('os')
const http = require('http')

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PORT = 9279
const OUT = 'E:/EliaTV-Infinite-Canvas/assets/logo'
const SIZES = [1024, 512, 256, 128, 64, 48, 32, 16]

const getJSON = (p) => new Promise((res, rej) => {
  http.get({ host: '127.0.0.1', port: PORT, path: p }, (r) => {
    let b = ''
    r.on('data', (d) => { b += d })
    r.on('end', () => { try { res(JSON.parse(b)) } catch (e) { rej(e) } })
  }).on('error', rej)
})
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

;(async () => {
  const proc = spawn(CHROME, [
    '--headless=new', `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${path.join(os.tmpdir(), 'lg3')}`,
    '--no-first-run', '--disable-gpu', '--window-size=1400,900', 'about:blank',
  ], { stdio: 'ignore' })
  for (let i = 0; i < 40; i++) { try { await getJSON('/json/version'); break } catch { await sleep(250) } }

  const WS = require('ws')
  const t = (await getJSON('/json/list')).find((x) => x.type === 'page')
  const ws = new WS(t.webSocketDebuggerUrl, { perMessageDeflate: false, maxPayload: 256e6 })
  let id = 0
  const pend = new Map()
  const send = (m, p) => new Promise((r) => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method: m, params: p || {} })) })
  ws.on('message', (raw) => {
    let m; try { m = JSON.parse(raw.toString()) } catch { return }
    if (m.id && pend.has(m.id)) { pend.get(m.id)(m.result); pend.delete(m.id) }
  })
  await new Promise((r) => ws.on('open', r))
  await send('Runtime.enable')
  await send('Page.enable')

  const svg = fs.readFileSync(OUT + '/elia-mark.svg', 'utf-8')
  const mk = (w, h) => '<!doctype html><meta charset=utf-8><style>html,body{margin:0;background:transparent;overflow:hidden}' +
    '#b{width:' + w + 'px;height:' + h + 'px}</style><body><div id=b>' +
    svg.replace('width="512" height="512"', 'width="' + w + '" height="' + h + '"') + '</div></body>'

  for (const size of SIZES) {
    await send('Emulation.setDeviceMetricsOverride', { width: size, height: size, deviceScaleFactor: 1, mobile: false })
    // ★ 透明背景（关键，否则透明区域被合成成白色）
    await send('Emulation.setDefaultBackgroundColorOverride', { color: { r: 0, g: 0, b: 0, a: 0 } })
    await send('Page.navigate', { url: 'data:text/html;charset=utf-8,' + encodeURIComponent(mk(size, size)) })
    await sleep(900)
    // 等 SVG 真的画出来
    for (let i = 0; i < 25; i++) {
      const ok = await send('Runtime.evaluate', {
        expression: '(function(){var s=document.querySelector("svg");if(!s)return 0;var b=s.getBBox();return (b.width>0&&b.height>0)?1:0})()',
        returnByValue: true,
      })
      if (ok && ok.result && ok.result.value === 1) break
      await sleep(160)
    }
    const ss = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
    if (ss && ss.data) {
      fs.writeFileSync(OUT + '/elia-' + size + '.png', Buffer.from(ss.data, 'base64'))
      console.log('  elia-' + size + '.png')
    } else {
      console.log('  ✗ 尺寸 ' + size + ' 截图失败')
    }
  }
  ws.close()
  proc.kill()
})().catch((e) => { console.error('失败:', e.message); process.exit(1) })
