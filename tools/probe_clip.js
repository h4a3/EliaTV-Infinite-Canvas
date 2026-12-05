const http=require('http')
const cdpList=()=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:9888,path:'/json/list'},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const d=await cdpList(); const t=d.find(x=>x.type==='page')
  if(!t){console.log('无页面');return}
  const WS=require('ws'); const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async e=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?('异常:'+a.exceptionDetails.text):undefined)}

  console.log('页面:', await ev('location.hash'))
  // 找画布里的文本输入框
  console.log('textarea 数量:', await ev('document.querySelectorAll("textarea").length'))
  console.log('preload clipboard 可用:', await ev('typeof (window.eliaDesktop&&window.eliaDesktop.clipboard)'))
  console.log('写入测试:', await ev('(function(){try{window.eliaDesktop.clipboard.writeText("ELIA_CLIP_TEST_123");return "ok"}catch(e){return "err:"+e.message}})()'))
  console.log('读回测试:', await ev('(function(){try{return window.eliaDesktop.clipboard.readText()}catch(e){return "err:"+e.message}})()'))
  ws.close()
})().catch(e=>console.log('失败:',e.message))
