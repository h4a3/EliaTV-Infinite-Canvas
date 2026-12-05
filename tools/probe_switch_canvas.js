
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9311
const A='5e4c96109986', B='7aa26d24366d'
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
const graphOf=(id)=>new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases/'+id+'/graph',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v11'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  const nodeText=()=>ev("[...document.querySelectorAll('.react-flow__node')].map(function(n){var t=n.querySelector('textarea');return t?t.value:(n.innerText||'').slice(0,30)}).join(' | ')")
  await send('Emulation.setDeviceMetricsOverride',{width:1500,height:950,deviceScaleFactor:1,mobile:false})

  console.log('=== 打开画布 A ===')
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+A})
  await sleep(6000)
  console.log('  节点数:', await ev('document.querySelectorAll(".react-flow__node").length'), '| 内容:', await nodeText())

  console.log('=== 切到画布 B ===')
  await ev("(function(){var b=[...document.querySelectorAll('.tl-trigger')].find(function(x){return x.getAttribute('title')==='切换画布'});if(b)b.click();return !!b})()")
  await sleep(800)
  console.log('  菜单项:', await ev("[...document.querySelectorAll('.tl-cv-item')].map(function(b){return b.innerText.trim()}).join(' | ')"))
  await ev("(function(){var b=[...document.querySelectorAll('.tl-cv-item')].find(function(x){return x.innerText.trim()==='画布 2'});if(b)b.click();return !!b})()")
  await sleep(6000)
  console.log('  hash:', await ev('location.hash'), '| 节点数:', await ev('document.querySelectorAll(".react-flow__node").length'), '| 内容:', await nodeText())

  console.log('=== 切回画布 A ===')
  await ev("(function(){var b=[...document.querySelectorAll('.tl-trigger')].find(function(x){return x.getAttribute('title')==='切换画布'});if(b)b.click();return !!b})()")
  await sleep(800)
  console.log('  菜单项:', await ev("[...document.querySelectorAll('.tl-cv-item')].map(function(b){return b.innerText.trim()}).join(' | ')"))
  await ev("(function(){var b=[...document.querySelectorAll('.tl-cv-item')].find(function(x){return x.innerText.trim()==='画布 1'});if(b)b.click();return !!b})()")
  await sleep(6000)
  console.log('  hash:', await ev('location.hash'), '| 节点数:', await ev('document.querySelectorAll(".react-flow__node").length'), '| 内容:', await nodeText())

  console.log('=== 数据库里两张画布 ===')
  const ga = await graphOf(A), gb = await graphOf(B)
  console.log('  A:', JSON.stringify((ga.nodes||[]).map(n=>n.data&&n.data.content)))
  console.log('  B:', JSON.stringify((gb.nodes||[]).map(n=>n.data&&n.data.content)))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
