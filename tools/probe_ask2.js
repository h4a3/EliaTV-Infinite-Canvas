const http=require('http'), {execSync}=require('child_process')
const cdpList=()=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:9888,path:'/json/list'},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const d=await cdpList(); const t=d.find(x=>x.type==='page')
  const WS=require('ws'); const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async e=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true});return a&&a.result?a.result.value:undefined}
  const clickText=(t)=>`[...document.querySelectorAll('.cd-actions .cd-btn')].find(b=>b.innerText==='${t}')?.click()`

  console.log('--- 测试① 点「取消」---')
  await ev("document.querySelectorAll('.win-btn')[2].click()")
  await sleep(2000)
  console.log('  弹窗在:', await ev('!!document.querySelector(".cd-card")'))
  await ev(clickText('取消')); await sleep(1500)
  console.log('  取消后弹窗还在吗:', await ev('!!document.querySelector(".cd-card")'), '(应 false)')
  console.log('  窗口还在吗:', await ev('!!document.querySelector(".win-controls")'), '(应 true)')

  console.log('--- 测试② 点「最小化到托盘」---')
  await ev("document.querySelectorAll('.win-btn')[2].click()")
  await sleep(2000)
  await ev(clickText('最小化到托盘')); await sleep(2000)
  console.log('  弹窗还在吗:', await ev('!!document.querySelector(".cd-card")'), '(应 false)')
  ws.close()
  // 进程是否还在
  try { const out=execSync('tasklist /FI "IMAGENAME eq electron.exe" /NH',{encoding:'utf8'}); console.log('  electron 进程还在:', out.trim().split(/\r?\n/).filter(x=>x.trim()).length, '个') } catch(e){ console.log('  查不到') }
})().catch(e=>console.log('失败:',e.message))
