
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9357
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v57'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
  await sleep(6000)

  // 打开 AI 对话面板
  console.log('打开 AI 面板:', await ev(`(function(){
    var b=[...document.querySelectorAll('button')].find(function(x){var t=(x.title||'');return t.indexOf('AI 对话')>=0||t.indexOf('对话栏')>=0||t.indexOf('AI对话')>=0});
    if(b){b.click();return 'ok:'+b.title} return '没找到按钮'})()`))
  await sleep(1200)

  console.log('把手数量:', await ev(`JSON.stringify({
    总:document.querySelectorAll('[class*="ds-rs-"]').length,
    列表:[...document.querySelectorAll('[class*="ds-rs-"]')].map(function(e){return (e.className.match(/ds-rs-\w+/)||[])[0]})
  })`))
  console.log('面板盒子:', await ev(`(function(){
    var a=document.querySelector('aside.fixed');if(!a)return '无面板';
    var r=a.getBoundingClientRect();
    return JSON.stringify({left:Math.round(r.left),right:Math.round(r.right),top:Math.round(r.top),h:Math.round(r.height),w:Math.round(r.width)})})()`))

  // 点分屏
  console.log('点分屏:', await ev(`(function(){
    var b=[...document.querySelectorAll('.ds-ico')].find(function(x){return (x.title||'').indexOf('分屏')>=0});
    if(b){b.click();return 'clicked'} return '没找到'})()`))
  await sleep(700)
  console.log('分屏后面板:', await ev(`(function(){
    var a=document.querySelector('aside.fixed');if(!a)return '无';
    var r=a.getBoundingClientRect();
    return JSON.stringify({left:Math.round(r.left),right:Math.round(r.right),top:Math.round(r.top),h:Math.round(r.height),窗口宽:window.innerWidth,窗口高:window.innerHeight,贴右:Math.abs(r.right-window.innerWidth)<2,满高:Math.abs(r.height-window.innerHeight)<2})})()`))
  console.log('分屏后把手:', await ev(`document.querySelectorAll('[class*="ds-rs-"]').length + ' 个'`))

  // 取消分屏
  await ev(`(function(){var b=[...document.querySelectorAll('.ds-ico')].find(function(x){return (x.title||'').indexOf('分屏')>=0});if(b)b.click()})()`)
  await sleep(600)

  // 收起 → 抓 Genie clip-path
  console.log('点收起:', await ev(`(function(){
    var b=[...document.querySelectorAll('.ds-ico')].find(function(x){return (x.title||'').indexOf('收起')>=0});
    if(b){b.click();return 'clicked'} return '没找到'})()`))
  await sleep(120)
  console.log('收起瞬间 clipPath:', await ev(`(function(){var a=document.querySelector('aside.fixed');return a?getComputedStyle(a).clipPath:'无'})()`))
  await sleep(400)
  console.log('收起完成 clipPath:', await ev(`(function(){var a=document.querySelector('aside.fixed');return a?getComputedStyle(a).clipPath+' | visibility='+getComputedStyle(a).visibility+' | transform='+getComputedStyle(a).transform.slice(0,30):'无'})()`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
