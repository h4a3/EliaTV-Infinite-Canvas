const { spawn } = require('child_process')
const http = require('http'); const path = require('path'); const os = require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9293
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'dg1')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'异常:'+a.exceptionDetails.text:undefined)}
  const clickAt=async(x,y,c=1)=>{await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:c,buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:c,buttons:0})}

  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>=2)||list.canvases[0]
  await send('Emulation.setDeviceMetricsOverride',{width:1500,height:950,deviceScaleFactor:1,mobile:false})
  await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}`})
  await sleep(6500)

  // 找能出 textarea 的节点
  const nodes=await ev(`[...document.querySelectorAll('.react-flow__node')].map(function(n,i){var r=n.getBoundingClientRect();return {i:i,x:Math.round(r.left+r.width/2),y:Math.round(r.top+40)}})`)
  let ok=null
  for(const n of (nodes||[])){ await clickAt(n.x,n.y,1); await sleep(200); await clickAt(n.x,n.y,2); await sleep(900);
    if(await ev('document.querySelectorAll("textarea").length')>0){ ok=n; break } }
  console.log('textarea 就绪:', ok?'是':'否')
  if(!ok){ ws.close(); proc.close(); return }

  // 打点：看事件能到哪一层
  console.log(await ev(`(function(){
    window.__seen=[];
    document.addEventListener('contextmenu', function(e){ window.__seen.push('document-capture:'+(e.target.tagName||'?')) }, true);
    window.addEventListener('contextmenu', function(e){ window.__seen.push('window-capture:'+(e.target.tagName||'?')) }, true);
    var ta=document.querySelector('textarea');
    ta.addEventListener('contextmenu', function(){ window.__seen.push('target:bubble') });
    var r=ta.getBoundingClientRect();
    ta.focus();
    ta.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:r.left+40,clientY:r.top+16}));
    return JSON.stringify(window.__seen);
  })()`))
  await sleep(600)

  // 看 body 里有没有新挂的元素（portal）
  console.log('body 子元素 class:', JSON.stringify(await ev(`[...document.body.children].map(e=>e.className&&String(e.className).slice(0,60))`)))
  console.log('z-90 元素:', await ev(`document.querySelectorAll('[class*="z-[90]"]').length`))
  console.log('含「全选」的按钮:', await ev(`[...document.querySelectorAll('button')].filter(b=>b.innerText.trim()==='全选').length`))
  // 直接看有没有任何 fixed 元素含「复制」
  console.log('fixed 元素数:', await ev(`[...document.querySelectorAll('div')].filter(d=>getComputedStyle(d).position==='fixed').length`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
