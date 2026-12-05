// 验证批量创作表节点：能从「添加」菜单创建、正常渲染、增删行/列有效。
const { spawn } = require('child_process')
const http = require('http')
const path = require('path')
const os = require('os')

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PORT = 9228
const getJSON = (p) => new Promise((res, rej) => {
  http.get({ host: '127.0.0.1', port: PORT, path: p }, (r) => {
    let b = ''; r.on('data', d => (b += d))
    r.on('end', () => { try { res(JSON.parse(b)) } catch (e) { rej(e) } })
  }).on('error', rej)
})
function post(p, body) {
  return new Promise((res) => {
    const d = JSON.stringify(body)
    const rq = http.request({ host: '127.0.0.1', port: 8100, path: p, method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(d) } },
      r => { let b = ''; r.on('data', x => (b += x)); r.on('end', () => { try { res(JSON.parse(b)) } catch { res({}) } }) })
    rq.on('error', () => res({})); rq.write(d); rq.end()
  })
}
function del(p) {
  return new Promise(res => {
    http.request({ host: '127.0.0.1', port: 8100, path: p, method: 'DELETE' },
      r => { r.resume(); r.on('end', res) }).on('error', res).end()
  })
}

async function main() {
  const proc = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${path.join(os.tmpdir(), 'bt-probe')}`, '--no-first-run',
    '--disable-gpu', '--window-size=1600,1000', 'about:blank'], { stdio: 'ignore' })
  for (let i = 0; i < 40; i++) {
    try { await getJSON('/json/version'); break } catch { await new Promise(r => setTimeout(r, 250)) }
  }
  const WS = require('ws')
  const t = (await getJSON('/json/list')).find(x => x.type === 'page')
  const ws = new WS(t.webSocketDebuggerUrl, { perMessageDeflate: false, maxPayload: 256e6 })
  let id = 0; const pending = new Map(); const errs = []
  const send = (m, p) => new Promise(r => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method: m, params: p || {} })) })
  await new Promise(r => ws.on('open', r))
  ws.on('message', raw => {
    let m; try { m = JSON.parse(raw.toString()) } catch { return }
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m.result); pending.delete(m.id); return }
    if (m.method === 'Runtime.exceptionThrown') errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text)
  })
  await send('Runtime.enable'); await send('Page.enable')

  const cv = await post('/api/canvases', { name: '__bt', ratio: '16:9' })
  await send('Page.navigate', { url: `http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}` })
  await new Promise(r => setTimeout(r, 4500))

  const ev = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true })
    return r && r.result ? r.result.value : undefined
  }

  // 打开「添加节点」面板（底部 Dock 的加号）
  // 先确保左栏展开（默认收起 → 菜单项不渲染）
  await ev(`(() => { const b=[...document.querySelectorAll('button')]
    .find(x => (x.title||'').includes('展开功能栏')); if(b){b.click(); return 'opened'} return 'no-toggle' })()`)
  await new Promise(r => setTimeout(r, 1200))

  const opened = await ev(`(() => {
    const b = [...document.querySelectorAll('button,[title]')]
      .find(x => (x.title||'').includes('批量创作表'));
    if (b) { b.click(); return 'CLICKED_RAIL_ITEM'; }
    return 'NOT_IN_RAIL';
  })()`)
  await new Promise(r => setTimeout(r, 1800))
  console.log('   面板文本:', String(await ev(`(document.querySelector('.node-add-panel,[class*=add-panel],[class*=panel]')||{innerText:''}).innerText||''`)).slice(0,260).replace(/\n/g,' | '))

  const added = await ev(`(() => {
    // 右键菜单里的项class 不固定，按可见文本找
    const all = [...document.querySelectorAll('button,[role=menuitem],div')];
    const it = all.find(x => {
      const t = (x.innerText||'').trim();
      return t.includes('批量创作表') && x.offsetHeight > 0 && t.length < 20;
    });
    if (!it) return 'NOT_IN_MENU:' + all.filter(x=>x.offsetHeight>0).length;
    it.click(); return 'CLICKED';
  })()`)
  await new Promise(r => setTimeout(r, 1600))

  const state = await ev(`(() => JSON.stringify({
    nodes: document.querySelectorAll('.react-flow__node').length,
    hasBt: !!document.querySelector('.bt-root'),
    title: (document.querySelector('.bt-root .node-title')||{}).innerText||'',
    rows: document.querySelectorAll('.bt-row').length,
    refCols: document.querySelectorAll('.bt-head .bt-th').length - 2,
    hasGlobal: !!document.querySelector('.bt-global input'),
    hasModelSel: !!document.querySelector('.bt-sel'),
    gridTemplate: (document.querySelector('.bt-row')||{}).style?.gridTemplateColumns||'',
  }))()`)
  console.log('① 创建批量表:', opened, '/', added)
  console.log('② 节点状态:', state)

  // 增删任务行
  await ev(`(() => { const b=[...document.querySelectorAll('.bt-bar button')]
    .find(x => x.innerText.includes('添加任务')); if(b){b.click(); return 'OK'} return 'NF' })()`)
  await new Promise(r => setTimeout(r, 800))
  console.log('③ 点「添加任务」后行数:',
    await ev(`document.querySelectorAll('.bt-row').length`))

  // 增删参考列
  await ev(`(() => { const b=document.querySelector('.bt-bar .bt-fld:nth-of-type(2) .bt-ico:last-child')
    || [...document.querySelectorAll('.bt-ico')].find(x=>x.title==='新增参考图');
    if(b){b.click(); return 'OK'} return 'NF' })()`)
  await new Promise(r => setTimeout(r, 800))
  console.log('④ 点「新增参考图」后列数:',
    await ev(`document.querySelectorAll('.bt-head .bt-th').length - 2`))

  // 填全局提示词
  await ev(`(() => { const i=document.querySelector('.bt-global input');
    if(!i) return 'NF';
    const s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
    s.call(i,'一只猫在奔跑'); i.dispatchEvent(new Event('input',{bubbles:true})); return 'OK' })()`)
  await new Promise(r => setTimeout(r, 700))
  console.log('⑤ 全局提示词:', await ev(`(document.querySelector('.bt-global input')||{}).value`))

  const shot = await send('Page.captureScreenshot', { format: 'png' })
  if (shot?.data) {
    require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_batch.png', Buffer.from(shot.data, 'base64'))
    console.log('截图: data/logs/probe_batch.png')
  }
  await del(`/api/canvases/${cv.id}`)
  console.log(errs.length ? '❌ 异常: ' + String(errs[0]).slice(0, 180) : '✅ 无异常')
  ws.close(); proc.kill()
}
main().catch(e => { console.error('失败:', e.message); process.exit(1) })