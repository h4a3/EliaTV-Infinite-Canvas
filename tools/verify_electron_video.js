
const http=require('http'); const PORT=9888
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  if(!t){ console.log('无页面'); return }
  const WS=require('ws'); const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  const moveTo=async(x,y)=>send('Input.dispatchMouseEvent',{type:'mouseMoved',x,y,buttons:0})
  const clickAt=async(x,y)=>{await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1,buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1,buttons:0})}
  const tval=()=>ev(`(function(){var v=document.querySelector('video');return v?Number(v.currentTime).toFixed(2)+' paused='+v.paused:'无video'})()`)

  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/397d13cf2367'})
  await sleep(6000)
  const box = await ev(`(function(){var v=document.querySelector('video');if(!v)return null;var r=v.getBoundingClientRect();return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)}})()`)
  if(!box){ console.log('无视频节点'); ws.close(); return }
  console.log('【Electron 实测】')
  await moveTo(box.x,box.y); await sleep(300)
  await clickAt(box.x,box.y); await sleep(1600)
  console.log('  播放中:', await tval())
  await clickAt(box.x-520,150); await sleep(600)
  console.log('  点空白后:', await tval(), '← 期望 0.00 paused=true')
  ws.close()
})().catch(e=>console.log('失败:',e.message))
