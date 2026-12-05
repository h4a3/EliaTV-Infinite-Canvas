
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9387
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v87'),'--no-first-run','--disable-gpu','--window-size=1600,1000','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  // 捕获控制台错误
  const errs=[]; await send('Runtime.enable')
  ws.on('message',raw=>{try{const m=JSON.parse(raw.toString()); if(m.method==='Runtime.consoleAPICalled'&&m.params.type==='error') errs.push((m.params.args||[]).map(a=>a.value||a.description).join(' '))}catch{}})
  await send('Emulation.setDeviceMetricsOverride',{width:1600,height:1000,deviceScaleFactor:1,mobile:false})
  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>=2)||list.canvases[0]
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+cv.id})
  await sleep(6500)
  // 先打开「素材库」下拉，再点里面的「风格库」
  console.log('打开素材库:', await ev(`(function(){
    var b=[...document.querySelectorAll('button')].find(function(x){return (x.title||'').indexOf('素材库')>=0});
    if(b){b.click();return 'ok'} return '没找到素材库按钮'})()`))
  await sleep(800)
  console.log('点风格库菜单项:', await ev(`(function(){
    var b=[...document.querySelectorAll('button')].find(function(x){return (x.innerText||'').trim().indexOf('风格库')===0});
    if(b){b.click();return 'ok'} return '没找到菜单项'})()`))
  await sleep(2000)
  console.log('aside 数量:', await ev(`document.querySelectorAll('aside').length`))
  console.log('所有含"风格"的元素:', await ev(`[...document.querySelectorAll('*')].filter(function(e){return e.children.length===0 && (e.innerText||'').indexOf('风格')>=0}).map(function(e){return e.tagName+':'+e.innerText.trim().slice(0,16)}).slice(0,10).join(' | ')`))
  console.log('输入框 placeholder:', await ev(`[...document.querySelectorAll('input')].map(function(i){return i.placeholder}).filter(Boolean).join(' | ')`))
  console.log('按钮总数:', await ev(`document.querySelectorAll('button').length`))
  console.log('按钮文本样本:', await ev(`[...document.querySelectorAll('button')].map(function(b){return (b.innerText||'').trim()}).filter(Boolean).slice(0,16).join(' | ')`))
  console.log('含"姿态图鉴"文字:', await ev(`document.body.innerText.indexOf('姿态图鉴')>=0`))
  console.log('控制台错误:', JSON.stringify(errs.slice(0,3)))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
