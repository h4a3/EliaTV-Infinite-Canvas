
const { spawn } = require('child_process')
const http = require('http'); const path = require('path'); const os = require('os')
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'; const PORT = 9301
const getJSON = (p) => new Promise((res, rej) => { http.get({host:'127.0.0.1',port:PORT,path:p}, r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej) })
const sleep = (ms) => new Promise(r => setTimeout(r, ms))
;(async () => {
  const proc = spawn(CHROME, ['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v1'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'], {stdio:'ignore'})
  for (let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  const dbl=async(x,y)=>{await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1,buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1,buttons:0});await sleep(120);await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:2,buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:2,buttons:0})}
  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>=2)||list.canvases[0]
  await send('Emulation.setDeviceMetricsOverride',{width:1500,height:950,deviceScaleFactor:1,mobile:false})
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+cv.id})
  await sleep(6500)
  const nodes=await ev("[...document.querySelectorAll('.react-flow__node')].map(function(n,i){var r=n.getBoundingClientRect();return {i:i,x:Math.round(r.left+r.width/2),y:Math.round(r.top+40)}})")
  let ok=null
  for(const n of (nodes||[])){await dbl(n.x,n.y);await sleep(900);if(await ev('document.querySelectorAll("textarea").length')>0){ok=n;break}}
  console.log('编辑态:', ok?'是':'否')
  if(ok){
    await ev("(function(){var ta=document.querySelector('textarea');ta.focus();var s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;s.call(ta,'左对齐测试 ABC');ta.dispatchEvent(new Event('input',{bubbles:true}));return 1})()")
    await sleep(500)
    console.log('textarea text-align:', await ev("getComputedStyle(document.querySelector('textarea')).textAlign"))
    const b=await ev("(function(){var el=document.querySelector('.composer-send');if(!el)return null;var cs=getComputedStyle(el);return {radius:cs.borderRadius,bg:cs.backgroundColor,color:cs.color,w:cs.width,h:cs.height}})()")
    console.log('.composer-send:', JSON.stringify(b))
    const sc=await ev("(function(){var el=document.querySelector('.sc-send');if(!el)return null;var cs=getComputedStyle(el);return {radius:cs.borderRadius,bg:cs.backgroundColor,color:cs.color}})()")
    console.log('.sc-send:', JSON.stringify(sc))
  }
  // 侧栏按钮（主界面）
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/'})
  await sleep(3500)
  console.log('侧栏发送按钮:', JSON.stringify(await ev("(function(){var b=[...document.querySelectorAll('button')].find(function(x){return x.getAttribute('title')&&x.getAttribute('title').indexOf('发送')>=0});if(!b)return null;var cs=getComputedStyle(b);return {radius:cs.borderRadius,bg:cs.backgroundColor,color:cs.color}})()")))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
