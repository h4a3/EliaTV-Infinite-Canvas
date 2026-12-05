
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9323
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v23'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>=2)||list.canvases[0]
  await send('Emulation.setDeviceMetricsOverride',{width:1500,height:950,deviceScaleFactor:1,mobile:false})
  // headless 默认 prefers-reduced-motion: reduce → 强制成 no-preference 才能验证动画
  await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'no-preference'}]})
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+cv.id})
  await sleep(6000)
  console.log('画布:', cv.name)
  console.log('reduced-motion:', await ev("matchMedia('(prefers-reduced-motion: reduce)').matches"))
  console.log('节点层级:', await ev("(function(){var c=document.querySelector('.canvas-node');return c?(c.parentElement.className+' / 直接父是否 .react-flow__node: '+c.parentElement.classList.contains('react-flow__node')):'无'})()"))
  console.log('动画:', await ev(`(function(){
    var el=document.querySelector('.react-flow__node > .canvas-node');
    if(!el) return '没找到 .canvas-node';
    var cs=getComputedStyle(el);
    return JSON.stringify({name:cs.animationName, dur:cs.animationDuration, timing:cs.animationTimingFunction})})()`))
  console.log('节点定位未被破坏:', await ev(`(function(){
    var n=document.querySelector('.react-flow__node');
    return JSON.stringify({外层transform:getComputedStyle(n).transform, dataId:n.getAttribute('data-id')})})()`))
  console.log('节点屏幕位置:', await ev(`(function(){
    return [...document.querySelectorAll('.react-flow__node')].map(function(n){var r=n.getBoundingClientRect();return [Math.round(r.left),Math.round(r.top)]}).join(' | ')})()`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
