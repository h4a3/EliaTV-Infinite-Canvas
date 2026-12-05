
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9383
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v83'),'--no-first-run','--disable-gpu','--window-size=1600,1000','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  await send('Emulation.setDeviceMetricsOverride',{width:1600,height:1000,deviceScaleFactor:1,mobile:false})
  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>=2)||list.canvases[0]
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+cv.id})
  await sleep(6500)

  await ev(`(function(){var b=[...document.querySelectorAll('button')].find(function(x){return (x.title||'').indexOf('素材库')>=0});if(b)b.click()})()`)
  await sleep(800)
  await ev(`(function(){var b=[...document.querySelectorAll('button')].find(function(x){return (x.innerText||'').trim().indexOf('风格库')===0});if(b)b.click()})()`)
  await sleep(2000)
  console.log('板块按钮:', await ev(`[...document.querySelectorAll('button')].map(function(b){return b.innerText.trim()}).filter(function(t){return ['风格','姿态图鉴','衣装图鉴'].indexOf(t)>=0}).join(' | ')`))

  console.log('--- 切到姿态图鉴 ---')
  await ev(`[...document.querySelectorAll('button')].find(function(b){return b.innerText.trim()==='姿态图鉴'})?.click()`)
  await sleep(3500)
  console.log('  提示行:', await ev(`(function(){var el=[...document.querySelectorAll('div')].find(function(d){return (d.innerText||'').indexOf('组姿态')>=0 && d.children.length<4});return el?el.innerText.trim().slice(0,60):'没找到'})()`))
  console.log('  卡片数:', await ev(`document.querySelectorAll('img[src*="/api/refs/img"]').length`))
  console.log('  首卡片图片:', await ev(`(function(){var i=document.querySelector('img[src*="/api/refs/img"]');return i?i.getAttribute('src'):'无'})()`))
  console.log('  图片已加载:', await ev(`(function(){var i=document.querySelector('img[src*="/api/refs/img"]');return i?(i.complete&&i.naturalWidth>0?'是 '+i.naturalWidth+'px':'否'):'无'})()`))

  console.log('--- 切到衣装图鉴 ---')
  await ev(`[...document.querySelectorAll('button')].find(function(b){return b.innerText.trim()==='衣装图鉴'})?.click()`)
  await sleep(9000)
  console.log('  分类:', await ev(`[...document.querySelectorAll('button')].map(function(b){return b.innerText.trim()}).filter(function(t){return t.indexOf('·')>0 && /春|夏|秋|冬|全部/.test(t)}).join(' | ')`))
  console.log('  卡片数:', await ev(`document.querySelectorAll('img[src*="/api/refs/img"]').length`))
  console.log('  首批渲染(应=60):', await ev(`document.querySelectorAll('img[src*="costume"]').length`))
  console.log('  加载更多按钮:', await ev(`(function(){var b=[...document.querySelectorAll('button')].find(function(x){return (x.innerText||'').indexOf('加载更多')>=0});return b?b.innerText.trim():'无'})()`))
  console.log('  衣装图已加载张数:', await ev(`[...document.querySelectorAll('img[src*="costume"]')].filter(function(i){return i.complete&&i.naturalWidth>0}).length`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
