
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9337
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v37'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  const clickAt=async(x,y,c)=>{await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:c,buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:c,buttons:0})}

  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>=2)||list.canvases[0]
  await send('Emulation.setDeviceMetricsOverride',{width:1500,height:950,deviceScaleFactor:1,mobile:false})
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+cv.id})
  await sleep(6000)
  const before = await ev('document.querySelectorAll(".react-flow__node").length')
  console.log('新建前节点数:', before)

  // 在画布空白处双击（看能不能建节点）
  await clickAt(760, 700, 1); await sleep(200)
  await clickAt(760, 700, 2); await sleep(400)
  const after = await ev('document.querySelectorAll(".react-flow__node").length')
  console.log('双击后节点数:', after, after>before ? '← 新建成功' : '← 没新建（可能弹了菜单）')

  // 立刻抓动画
  console.log('当前运行的动画:', await ev(`JSON.stringify(document.getAnimations().map(function(a){
    return {name:a.animationName || (a.effect && a.effect.getKeyframes && 'css'), state:a.playState, t:Math.round(a.currentTime||0)}
  }))`))
  // 再等 1.2s，看新节点的 clip-path 是否已归零（动画结束）
  await sleep(1200)
  console.log('1.2s 后新节点样式:', await ev(`(function(){
    var ns=document.querySelectorAll('.react-flow__node');
    var n=ns[ns.length-1];
    if(!n) return '无';
    var c=n.querySelector('.canvas-node');
    if(!c) return '无 canvas-node';
    var cs=getComputedStyle(c);
    return JSON.stringify({clip:cs.clipPath, opacity:cs.opacity, anim:cs.animationName})})()`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
