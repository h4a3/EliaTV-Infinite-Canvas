
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9379
const CID='397d13cf2367'
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v79'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  await send('Emulation.setDeviceMetricsOverride',{width:1500,height:950,deviceScaleFactor:1,mobile:false})
  console.log('进入画布（此时后台应有一条已跑 2 分 10 秒的任务）...')
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+CID})
  await sleep(7000)
  console.log('节点里显示的状态文字:', await ev(`(function(){
    var n=[...document.querySelectorAll('.react-flow__node')].find(function(x){return x.querySelector('video')});
    if(!n) return '无视频节点';
    var txt=(n.innerText||'').replace(/\\s+/g,' ').trim();
    return txt.slice(0,90)})()`))
  console.log('进度百分比:', await ev(`(function(){
    var t=document.body.innerText.match(/生成中\\s*(\\d+)%/);
    return t? t[1]+'%' : '没找到「生成中 N%」'})()`))
  console.log('（期望不是 0% —— 应该已经跳到一截，因为任务已跑 2 分钟）')
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
