
const { spawn } = require('child_process')
const http = require('http'); const path = require('path'); const os = require('os')
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PORT = 9297
const getJSON = (p) => new Promise((res, rej) => {
  http.get({ host: '127.0.0.1', port: PORT, path: p }, (r) => {
    let b = ''; r.on('data', (d) => b += d)
    r.on('end', () => { try { res(JSON.parse(b)) } catch (e) { rej(e) } })
  }).on('error', rej)
})
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
;(async () => {
  const proc = spawn(CHROME, ['--headless=new', '--remote-debugging-port=' + PORT,
    '--user-data-dir=' + path.join(os.tmpdir(), 'wc5'), '--no-first-run', '--disable-gpu',
    '--window-size=1500,950', 'about:blank'], { stdio: 'ignore' })
  for (let i = 0; i < 40; i++) { try { await getJSON('/json/version'); break } catch { await sleep(250) } }
  const WS = require('ws')
  const t = (await getJSON('/json/list')).find((x) => x.type === 'page')
  const ws = new WS(t.webSocketDebuggerUrl, { perMessageDeflate: false, maxPayload: 256e6 })
  let id = 0; const pend = new Map()
  const send = (m, p) => new Promise((r) => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method: m, params: p || {} })) })
  ws.on('message', (raw) => { let m; try { m = JSON.parse(raw.toString()) } catch { return } if (m.id && pend.has(m.id)) { pend.get(m.id)(m.result); pend.delete(m.id) } })
  await new Promise((r) => ws.on('open', r))
  const ev = async (e) => { const a = await send('Runtime.evaluate', { expression: e, returnByValue: true, awaitPromise: true }); return a && a.result ? a.result.value : (a && a.exceptionDetails ? 'ERR:' + a.exceptionDetails.text : undefined) }
  // ⚠️ 真实鼠标点击（带 mousedown → 这会触发 blur，是暴露问题的关键）
  const realClick = async (x, y) => {
    await send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1, buttons: 1 })
    await sleep(60)
    await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1, buttons: 0 })
  }
  const dblClick = async (x, y) => {
    await send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 1, buttons: 1 })
    await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 1, buttons: 0 })
    await sleep(120)
    await send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: 2, buttons: 1 })
    await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: 2, buttons: 0 })
  }

  const list = await new Promise((r) => http.get('http://127.0.0.1:8100/api/canvases', (x) => { let b = ''; x.on('data', (c) => b += c); x.on('end', () => r(JSON.parse(b))) }))
  const cv = list.canvases.find((c) => c.node_count >= 2) || list.canvases[0]
  await send('Emulation.setDeviceMetricsOverride', { width: 1500, height: 950, deviceScaleFactor: 1, mobile: false })
  await send('Page.navigate', { url: 'http://127.0.0.1:8100/#/c/' + cv.id })
  await sleep(6500)
  console.log('画布:', cv.name)

  await ev("window.__clip=''; Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:function(t){window.__clip=String(t);return Promise.resolve()},readText:function(){return Promise.resolve(window.__clip)}}})")

  const nodes = await ev("[...document.querySelectorAll('.react-flow__node')].map(function(n,i){var r=n.getBoundingClientRect();return {i:i,x:Math.round(r.left+r.width/2),y:Math.round(r.top+40)}})")
  let ok = null
  for (const n of (nodes || [])) { await dblClick(n.x, n.y); await sleep(900); if (await ev('document.querySelectorAll("textarea").length') > 0) { ok = n; break } }
  console.log('进入编辑态:', ok ? '是' : '否')
  if (!ok) { ws.close(); proc.kill(); return }

  // 写内容 + 选中
  await ev("(function(){var ta=document.querySelector('textarea');ta.focus();var s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;s.call(ta,'hello ELIA world');ta.dispatchEvent(new Event('input',{bubbles:true}));ta.setSelectionRange(0,5);return 1})()")
  await sleep(400)

  const fire = "(function(){var ta=document.querySelector('textarea');var r=ta.getBoundingClientRect();ta.focus();ta.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:r.left+40,clientY:r.top+16}));return 1})()"
  const btnPos = (label) => "[...document.querySelectorAll('button')].filter(function(b){return b.innerText.trim().startsWith('" + label + "')}).map(function(b){var r=b.getBoundingClientRect();return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2),disabled:b.disabled}})[0]"
  const edState = "JSON.stringify({textarea:document.querySelectorAll('textarea').length, menu:document.querySelectorAll('[class*=z-\\\\[90\\\\]]').length, value:(document.querySelector('textarea')||{}).value})"

  await ev(fire); await sleep(700)
  console.log('① 右键后:', await ev(edState))

  // ★ 真实鼠标点「复制」
  const pCopy = await ev(btnPos('复制'))
  console.log('   复制按钮位置:', JSON.stringify(pCopy))
  await realClick(pCopy.x, pCopy.y); await sleep(800)
  console.log('② 真实点击「复制」后:', await ev(edState))
  console.log('   剪贴板:', JSON.stringify(await ev('window.__clip')))

  // ★ 再右键 → 点全选（真实点击）
  await ev(fire); await sleep(600)
  const pAll = await ev(btnPos('全选'))
  await realClick(pAll.x, pAll.y); await sleep(700)
  console.log('③ 真实点击「全选」后:', await ev(edState))
  console.log('   选中内容:', JSON.stringify(await ev("(function(){var ta=document.querySelector('textarea');return ta?ta.value.slice(ta.selectionStart,ta.selectionEnd):'NO-TA'})()")))

  // ★ 点复制（全选后）
  const pCopy2 = await ev(btnPos('复制'))
  await realClick(pCopy2.x, pCopy2.y); await sleep(700)
  console.log('④ 全选后真实点击「复制」:', JSON.stringify(await ev('window.__clip')))
  console.log('   编辑态:', await ev("document.querySelectorAll('textarea').length>0?'仍在 ✅':'已退出 ❌'"))

  // ★ 清空 → 右键 → 真实点击「粘贴」
  await ev("(function(){var ta=document.querySelector('textarea');if(!ta)return 0;var s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;s.call(ta,'');ta.dispatchEvent(new Event('input',{bubbles:true}));ta.setSelectionRange(0,0);return 1})()")
  await sleep(400)
  await ev(fire); await sleep(600)
  const pPaste = await ev(btnPos('粘贴'))
  await realClick(pPaste.x, pPaste.y); await sleep(900)
  console.log('⑤ 真实点击「粘贴」后:', await ev(edState))
  await ev('window.dispatchEvent(new Event("resize"))'); await sleep(800)
  console.log('⑥ 重渲染后:', await ev(edState))
  ws.close(); proc.kill()
})().catch((e) => { console.error('失败:', e.message); process.exit(1) })
