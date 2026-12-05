const http=require('http')
const cdpList = () => new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:9888,path:'/json/list'},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
;(async()=>{
  const d = await cdpList()
  const t = d.find(x=>x.type==='page')
  if(!t){ console.log('无页面'); return }
  const WS=require('ws'); const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const expr = "(()=>{const b=document.querySelectorAll('.win-btn');if(b.length<3)return '按钮数='+b.length;b[2].click();return '已点关闭'})()"
  const a = await send('Runtime.evaluate',{expression:expr,returnByValue:true})
  console.log('关闭按钮:', a && a.result ? a.result.value : '?')
  ws.close()
})().catch(e=>console.log('失败:',e.message))
