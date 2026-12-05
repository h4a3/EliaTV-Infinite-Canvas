
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9371
const CID='397d13cf2367'
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,
    '--user-data-dir='+path.join(os.tmpdir(),'v71'),'--no-first-run','--disable-gpu',
    '--autoplay-policy=no-user-gesture-required','--mute-audio','--window-size=1500,950','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  const moveTo=async(x,y)=>send('Input.dispatchMouseEvent',{type:'mouseMoved',x,y,buttons:0})
  const clickAt=async(x,y)=>{await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1,buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1,buttons:0})}
  const tval=()=>ev(`(function(){var v=document.querySelector('video');return v?Number(v.currentTime).toFixed(2)+' / paused='+v.paused:'无'})()`)
  await send('Emulation.setDeviceMetricsOverride',{width:1500,height:950,deviceScaleFactor:1,mobile:false})
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+CID})
  await sleep(6500)
  const box = await ev(`(function(){var v=document.querySelector('video');if(!v)return null;var r=v.getBoundingClientRect();return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)}})()`)
  if(!box){ console.log('无视频'); ws.close(); proc.kill(); return }

  console.log('=== 路径A：点击锁定 → 播到中途 → 点画布空白 ===')
  await moveTo(box.x,box.y); await sleep(300)
  await clickAt(box.x,box.y); await sleep(1500)          // 播到 ~1.5s
  await moveTo(box.x-520, 150); await sleep(300)         // 移开（锁定应继续）
  console.log('  播到中途:', await tval())
  await clickAt(box.x-520, 150); await sleep(120)        // 点空白
  console.log('  点空白后 0.12s:', await tval())
  await sleep(400); console.log('  点空白后 0.5s :', await tval())
  await sleep(800); console.log('  点空白后 1.3s :', await tval())

  console.log('=== 路径B：悬停播 → 直接移出（不点击）===')
  await moveTo(box.x,box.y); await sleep(1400)
  console.log('  悬停播到:', await tval())
  await moveTo(box.x-520, 150); await sleep(120)
  console.log('  移出后 0.12s:', await tval())
  await sleep(600); console.log('  移出后 0.7s :', await tval())

  console.log('=== 路径C：锁定播 → 点侧栏（非画布）===')
  await moveTo(box.x,box.y); await sleep(300)
  await clickAt(box.x,box.y); await sleep(1500)
  console.log('  播到中途:', await tval())
  const side = await ev(`(function(){var d=[...document.querySelectorAll('.dock, .dock-ico, aside')][0];if(!d)return {x:20,y:20};var r=d.getBoundingClientRect();return {x:Math.round(r.left+10),y:Math.round(r.top+10)}})()`)
  await clickAt(side.x, side.y); await sleep(500)
  console.log('  点侧栏后:', await tval())
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
