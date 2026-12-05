const http=require('http')
const cdpList=()=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:9888,path:'/json/list'},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const d=await cdpList(); const t=d.find(x=>x.type==='page')
  const WS=require('ws'); const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async e=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?('异常:'+a.exceptionDetails.text):undefined)}
  const clickAt=async(x,y,count=1)=>{
    await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:count,buttons:1})
    await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:count,buttons:0})
  }
  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>0)||list.canvases[0]
  await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}`})
  await sleep(6000)

  // 节点位置
  const pos = await ev(`(function(){
    var n=document.querySelector('.react-flow__node'); if(!n) return null;
    var r=n.getBoundingClientRect();
    return {x:Math.round(r.left+r.width/2), y:Math.round(r.top+r.height/2)};
  })()`)
  console.log('节点位置:', JSON.stringify(pos))
  if(!pos){ console.log('没有节点'); ws.close(); return }

  // 真实双击进入编辑
  await clickAt(pos.x,pos.y,1); await sleep(300)
  await clickAt(pos.x,pos.y,2); await sleep(1500)
  console.log('textarea 数:', await ev('document.querySelectorAll("textarea").length'))
  console.log('当前焦点元素:', await ev('document.activeElement && document.activeElement.tagName'))

  // 设置剪贴板 + 右键 + 粘贴
  await ev('window.eliaDesktop.clipboard.writeText("PASTED_OK")')
  const taPos = await ev(`(function(){var ta=document.querySelector('textarea');if(!ta)return null;var r=ta.getBoundingClientRect();return {x:Math.round(r.left+40),y:Math.round(r.top+20)}})()`)
  if(!taPos){ console.log('还是没有 textarea'); ws.close(); return }
  await clickAt(taPos.x,taPos.y,1); await sleep(300)
  await send('Input.dispatchMouseEvent',{type:'mousePressed',x:taPos.x,y:taPos.y,button:'right',clickCount:1,buttons:2})
  await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:taPos.x,y:taPos.y,button:'right',clickCount:1,buttons:0})
  await sleep(700)
  console.log('菜单按钮:', await ev(`[...document.querySelectorAll('button')].map(b=>b.innerText.trim()).filter(x=>['复制','剪切','粘贴','全选'].includes(x)).join(' | ')`))
  console.log('粘贴前 value:', JSON.stringify(await ev(`(document.querySelector('textarea')||{}).value`)))
  await ev(`[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='粘贴')?.click()`)
  await sleep(900)
  console.log('粘贴后 value:', JSON.stringify(await ev(`(document.querySelector('textarea')||{}).value`)))
  // 再点节点外触发重渲染，看内容是否被覆盖回去
  await ev('window.dispatchEvent(new Event("resize"))'); await sleep(700)
  console.log('重渲染后 value:', JSON.stringify(await ev(`(document.querySelector('textarea')||{}).value`)))
  ws.close()
})().catch(e=>console.log('失败:',e.message))
