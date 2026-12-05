
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9317
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v17'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+cv.id})
  await sleep(6500)
  // 打开快捷键面板（dock 里那个按钮）
  console.log('打开面板:', await ev(`(function(){
    var b=document.querySelector('button[title*="快捷键"]') || [...document.querySelectorAll('button')].find(function(x){return (x.title||'').indexOf('快捷键')>=0});
    if(b){b.click();return 'clicked:'+(b.title||'')} return '没找到按钮'})()`))
  await sleep(1200)
  console.log(await ev(`(function(){
    var panel=document.querySelector('.rounded-2xl');
    var inp=document.querySelector('input[placeholder="搜索快捷键"]');
    if(!inp) return '搜索框没找到';
    var wrap=inp.parentElement;   // 搜索框壳（直接父元素）
    var xBtn=[...document.querySelectorAll('button')].find(function(b){return b.querySelector('svg') && b.getBoundingClientRect().width<40 && b.getBoundingClientRect().width>20 && b.closest('.rounded-2xl')});
    var rw=wrap.getBoundingClientRect();
    var rb=xBtn?xBtn.getBoundingClientRect():null;
    var grid=document.querySelector('.grid.grid-cols-4');
    var rg=grid?grid.getBoundingClientRect():null;
    return JSON.stringify({
      搜索框中心Y: Math.round(rw.top+rw.height/2),
      关闭钮中心Y: rb?Math.round(rb.top+rb.height/2):'?',
      两者差: rb?Math.round((rw.top+rw.height/2)-(rb.top+rb.height/2)):null,
      搜索框宽: Math.round(rw.width),
      搜索框右边缘: Math.round(rw.right),
      关闭钮左边缘: rb?Math.round(rb.left):null,
      内容区顶: rg?Math.round(rg.top):null
    },null,0)})()`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
