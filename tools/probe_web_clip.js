
const { spawn } = require('child_process')
const http = require('http'); const path = require('path'); const os = require('os')
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PORT = 9295
const getJSON = (p) => new Promise((res, rej) => {
  http.get({ host: '127.0.0.1', port: PORT, path: p }, (r) => {
    let b = ''; r.on('data', (d) => b += d)
    r.on('end', () => { try { res(JSON.parse(b)) } catch (e) { rej(e) } })
  }).on('error', rej)
})
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const FIND = "var b=[...document.querySelectorAll('.z-\\\\[90\\\\] button')]"
;(async () => {
  const proc = spawn(CHROME, ['--headless=new', '--remote-debugging-port=' + PORT,
    '--user-data-dir=' + path.join(os.tmpdir(), 'wc3'), '--no-first-run', '--disable-gpu',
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
  const clickAt = async (x, y, c = 1) => { await send('Input.dispatchMouseEvent', { type: 'mousePressed', x, y, button: 'left', clickCount: c, buttons: 1 }); await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x, y, button: 'left', clickCount: c, buttons: 0 }) }

  const list = await new Promise((r) => http.get('http://127.0.0.1:8100/api/canvases', (x) => { let b = ''; x.on('data', (c) => b += c); x.on('end', () => r(JSON.parse(b))) }))
  const cv = list.canvases.find((c) => c.node_count >= 2) || list.canvases[0]
  await send('Emulation.setDeviceMetricsOverride', { width: 1500, height: 950, deviceScaleFactor: 1, mobile: false })
  await send('Page.navigate', { url: 'http://127.0.0.1:8100/#/c/' + cv.id })
  await sleep(6500)
  console.log('画布:', cv.name)

  await ev("window.__clip=''; Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:function(t){window.__clip=String(t);return Promise.resolve()},readText:function(){return Promise.resolve(window.__clip)}}})")

  const nodes = await ev("[...document.querySelectorAll('.react-flow__node')].map(function(n,i){var r=n.getBoundingClientRect();return {i:i,x:Math.round(r.left+r.width/2),y:Math.round(r.top+40)}})")
  let ok = null
  for (const n of (nodes || [])) { await clickAt(n.x, n.y, 1); await sleep(200); await clickAt(n.x, n.y, 2); await sleep(900); if (await ev('document.querySelectorAll("textarea").length') > 0) { ok = n; break } }
  console.log('进入编辑态:', ok ? '是' : '否')
  if (!ok) { ws.close(); proc.kill(); return }

  // 准备内容：写入 + 选中前 5 字符
  console.log('写入内容:', await ev("(function(){var ta=document.querySelector('textarea');ta.focus();var s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;s.call(ta,'hello ELIA world');ta.dispatchEvent(new Event('input',{bubbles:true}));ta.setSelectionRange(0,5);return ta.value.length+' 字符, 选中 0-5'})()"))
  await sleep(400)

  const fire = "(function(){var ta=document.querySelector('textarea');var r=ta.getBoundingClientRect();ta.focus();ta.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:r.left+40,clientY:r.top+16}));return 1})()"
  const menuBtns = "JSON.stringify([...document.querySelectorAll('button')].filter(function(b){var x=b.innerText.trim();return ['复制','剪切','粘贴','全选'].some(function(k){return x.startsWith(k)})}).map(function(b){return b.innerText.trim().split('Ctrl')[0].trim()+(b.disabled?'(灰)':'')}))"
  const clickBtn = (label) => "[...document.querySelectorAll('button')].filter(function(b){return b.innerText.trim().startsWith('" + label + "')})[0].click()"

  await ev(fire); await sleep(700)
  console.log('① 菜单:', await ev(menuBtns))

  await ev(clickBtn('复制')); await sleep(600)
  console.log('② 选中5字符点复制 → 剪贴板:', JSON.stringify(await ev('window.__clip')))

  // 取消选中，重新右键 → 全选 → 看复制是否变亮
  await ev("(function(){var ta=document.querySelector('textarea');ta.setSelectionRange(0,0);ta.blur();ta.focus();return 1})()")
  await ev(fire); await sleep(600)
  console.log('③ 无选中时菜单:', await ev(menuBtns))
  await ev(clickBtn('全选')); await sleep(600)
  console.log('④ 全选后菜单:', await ev(menuBtns))
  console.log('   全选内容:', JSON.stringify(await ev("(function(){var ta=document.querySelector('textarea');return ta.value.slice(ta.selectionStart,ta.selectionEnd)})()")))
  await ev(clickBtn('复制')); await sleep(500)
  console.log('⑤ 全选后复制 → 剪贴板:', JSON.stringify(await ev('window.__clip')))

  // 清空 → 粘贴
  await ev("(function(){var ta=document.querySelector('textarea');var s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;s.call(ta,'');ta.dispatchEvent(new Event('input',{bubbles:true}));ta.setSelectionRange(0,0);return 1})()")
  await sleep(400)
  await ev(fire); await sleep(600)
  console.log('⑥ 粘贴前菜单:', await ev(menuBtns))
  await ev(clickBtn('粘贴')); await sleep(900)
  const v1 = await ev("(document.querySelector('textarea')||{}).value")
  await ev('window.dispatchEvent(new Event("resize"))'); await sleep(800)
  const v2 = await ev("(document.querySelector('textarea')||{}).value")
  console.log('⑦ 粘贴后 value:', JSON.stringify(v1))
  console.log('⑧ 重渲染后 value:', JSON.stringify(v2), v1 === v2 && v1 ? '← 持久化 ✅' : '← 被覆盖 ❌')
  ws.close(); proc.kill()
})().catch((e) => { console.error('失败:', e.message); process.exit(1) })
