
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9363
const CID='397d13cf2367'
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,
    '--user-data-dir='+path.join(os.tmpdir(),'v63'),'--no-first-run','--disable-gpu',
    '--autoplay-policy=no-user-gesture-required','--mute-audio',
    '--window-size=1500,950','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  const moveTo=async(x,y)=>{await send('Input.dispatchMouseEvent',{type:'mouseMoved',x,y,buttons:0})}
  const clickAt=async(x,y)=>{await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1,buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1,buttons:0})}
  const state=()=>ev(`(function(){var v=document.querySelector('video');if(!v)return '无video';
    return JSON.stringify({paused:v.paused, t:Number(v.currentTime).toFixed(1), ready:v.readyState, dur:Number(v.duration||0).toFixed(1)})})()`)

  await send('Emulation.setDeviceMetricsOverride',{width:1500,height:950,deviceScaleFactor:1,mobile:false})
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+CID})
  await sleep(6500)
  console.log('video 元素:', await ev(`document.querySelectorAll('video').length`))
  const box = await ev(`(function(){var v=document.querySelector('video');if(!v)return null;
    var r=v.getBoundingClientRect();
    return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2),w:Math.round(r.width),h:Math.round(r.height),
            inView:r.top>=0&&r.left>=0&&r.bottom<=window.innerHeight&&r.right<=window.innerWidth}})()`)
  console.log('视频区域:', JSON.stringify(box))
  if(!box){ ws.close(); proc.kill(); return }
  console.log('初始:', await state())

  console.log('--- ① 悬停视频 ---')
  await moveTo(box.x,box.y); await sleep(1200)
  console.log('  悬停中:', await state())

  console.log('--- ② 鼠标移出到画布空白 ---')
  await moveTo(box.x - 400, 120); await sleep(900)
  console.log('  移出后:', await state(), '（应为 paused:true —— 悬停播放的老行为）')

  console.log('--- ③ 点击视频（锁定播放）---')
  await moveTo(box.x,box.y); await sleep(300)
  await clickAt(box.x,box.y); await sleep(1200)
  console.log('  点击后:', await state())

  console.log('--- ④ 锁定后把鼠标移开（应继续播）---')
  await moveTo(box.x - 500, 140); await sleep(1500)
  console.log('  移开后:', await state(), '（应仍 paused:false = 锁定生效）')

  console.log('--- ⑤ 点画布空白（应结束播放）---')
  await clickAt(box.x - 500, 140); await sleep(1000)
  console.log('  点空白后:', await state(), '（应 paused:true 且 t≈0）')
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
