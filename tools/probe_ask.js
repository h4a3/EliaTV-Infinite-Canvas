const http=require('http')
const cdpList=()=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:9888,path:'/json/list'},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
;(async()=>{
  const d=await cdpList(); const t=d.find(x=>x.type==='page')
  if(!t){console.log('无页面');return}
  const WS=require('ws'); const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async e=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true});return a&&a.result?a.result.value:undefined}
  // 点关闭
  await ev("(function(){var b=document.querySelectorAll('.win-btn');if(b.length<3)return '按钮不足';b[2].click();return '已点'})()")
  await new Promise(r=>setTimeout(r,2500))
  console.log('弹窗卡片存在:', await ev('!!document.querySelector(".cd-card")'))
  console.log('标题:', await ev('(document.querySelector(".cd-title")||{}).innerText'))
  console.log('说明:', await ev('(document.querySelector(".cd-msg")||{}).innerText'))
  console.log('按钮:', await ev('[...document.querySelectorAll(".cd-actions .cd-btn")].map(b=>b.innerText).join(" | ")'))
  console.log('遮罩是应用内 div（非原生 dialog）:', await ev('!!document.querySelector(".cd-mask")'))
  ws.close()
})().catch(e=>console.log('失败:',e.message))
