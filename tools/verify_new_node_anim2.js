
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9341
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v41'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
  const before = await ev('document.querySelectorAll(".react-flow__node").length')
  console.log('新建前节点:', before)

  // 点 dock 的 +（真实点击）
  const pt = await ev("(function(){var b=document.querySelector('[data-add-trigger]');if(!b)return null;var r=b.getBoundingClientRect();return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)}})()")
  console.log('+ 按钮位置:', JSON.stringify(pt))
  if(!pt){ ws.close(); proc.kill(); return }
  await send('Input.dispatchMouseEvent',{type:'mousePressed',x:pt.x,y:pt.y,button:'left',clickCount:1,buttons:1})
  await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:pt.x,y:pt.y,button:'left',clickCount:1,buttons:0})
  await sleep(900)
  console.log('面板里可点的项:', await ev("[...document.querySelectorAll('button')].map(function(b){return b.innerText.trim().slice(0,8)}).filter(function(x){return x.length>0}).slice(0,14).join(' | ')"))
  // 找「文本」或第一个节点类型
  const clicked = await ev(`(function(){
    var cands=[...document.querySelectorAll('button')].filter(function(b){var t=b.innerText.trim();return t.indexOf('文本')===0||t==='文本'||t.indexOf('自己编写')>=0});
    if(cands.length){cands[0].click();return cands[0].innerText.trim().slice(0,12)}
    return '没找到文本按钮'})()`)
  console.log('点击:', clicked)
  await sleep(160)
  console.log('★ 新建瞬间正在跑的动画:', await ev(`JSON.stringify(document.getAnimations().map(function(a){return {n:a.animationName||'css', s:a.playState, t:Math.round(a.currentTime||0)}}))`))
  console.log('新建后节点数:', await ev('document.querySelectorAll(".react-flow__node").length'))
  await sleep(600)
  console.log('末节点 clip/opacity:', await ev(`(function(){var ns=document.querySelectorAll('.canvas-node');var c=ns[ns.length-1];if(!c)return '无';var cs=getComputedStyle(c);return cs.clipPath+' / '+cs.opacity})()`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
