
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9391
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v91'),'--no-first-run','--disable-gpu','--window-size=1600,1000','about:blank'],{stdio:'ignore'})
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
  const before = await ev('document.querySelectorAll(".react-flow__node").length')
  console.log('插入前节点数:', before)

  await ev(`(function(){var b=[...document.querySelectorAll('button')].find(function(x){return (x.title||'').indexOf('素材库')>=0});if(b)b.click()})()`)
  await sleep(800)
  await ev(`(function(){var b=[...document.querySelectorAll('button')].find(function(x){return (x.innerText||'').trim().indexOf('风格库')===0});if(b)b.click()})()`)
  await sleep(2000)
  await ev(`[...document.querySelectorAll('button')].find(function(b){return b.innerText.trim()==='姿态图鉴'})?.click()`)
  await sleep(4000)
  console.log('姿态首批渲染:', await ev(`document.querySelectorAll('img[src*="thumbs"]').length`), '| 加载更多:', await ev(`(function(){var b=[...document.querySelectorAll('button')].find(function(x){return (x.innerText||'').indexOf('加载更多')>=0});return b?b.innerText.trim():'无'})()`))

  console.log('点第一张姿态卡（插入画布）...')
  console.log('  点击:', await ev(`(function(){
    var img=document.querySelector('img[src*="thumbs"]');if(!img)return '无图';
    var card=img.closest('button');if(!card)return '无卡片';
    card.click();return '已点'})()`))
  await sleep(1500)
  console.log('  1.5s 后 toast:', await ev(`(function(){var t=document.body.innerText;var m=t.match(/(正在插入参考图|已插入画布|参考图拉取失败)[^\n]{0,20}/);return m?m[0]:'无'})()`))
  console.log('  卡片出现对勾(insert 已执行):', await ev(`!!document.querySelector('.lucide-check')`))
  await sleep(4000)
  const after = await ev('document.querySelectorAll(".react-flow__node").length')
  console.log('  10s 后节点数:', after, after>before ? '✅ 新增' : '❌ 没新增')
  console.log('  toast:', await ev(`(function(){var t=document.body.innerText;var m=t.match(/(正在插入参考图|已插入画布|参考图拉取失败)[^\n]{0,20}/);return m?m[0]:'无'})()`))
  console.log('  画布里的图片节点:', await ev(`document.querySelectorAll('.react-flow__node-image').length`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
