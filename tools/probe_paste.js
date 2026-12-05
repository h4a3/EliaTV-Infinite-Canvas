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

  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>0)||list.canvases[0]
  await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}`})
  await sleep(6000)
  console.log('textarea 数:', await ev('document.querySelectorAll("textarea").length'))

  // 直接对 textarea 测「粘贴」这条路径：先设剪贴板，再模拟菜单粘贴
  await ev('window.eliaDesktop.clipboard.writeText("PASTED_OK")')
  // 进入编辑态：双击节点
  console.log('双击节点:', await ev(`(function(){
    var ta=document.querySelector('textarea'); if(ta) return '已有 textarea';
    var n=document.querySelector('.react-flow__node'); if(!n) return '无节点';
    var r=n.getBoundingClientRect();
    n.dispatchEvent(new MouseEvent('dblclick',{bubbles:true,clientX:r.left+r.width/2,clientY:r.top+30}));
    return 'fired';
  })()`))
  await sleep(1500)
  console.log('textarea 数(双击后):', await ev('document.querySelectorAll("textarea").length'))

  // 右键 → 点粘贴
  console.log('右键:', await ev(`(function(){
    var ta=document.querySelector('textarea'); if(!ta) return 'no-ta';
    ta.focus(); ta.setSelectionRange(0,0);
    var r=ta.getBoundingClientRect();
    ta.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:r.left+30,clientY:r.top+20}));
    return 'fired';
  })()`))
  await sleep(600)
  console.log('菜单按钮:', await ev(`[...document.querySelectorAll('button')].map(b=>b.innerText.trim()).filter(x=>['复制','剪切','粘贴','全选'].includes(x)).join(' | ')`))
  await ev(`[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='粘贴')?.click()`)
  await sleep(800)
  console.log('粘贴后 DOM value:', JSON.stringify(await ev(`(document.querySelector('textarea')||{}).value`)))
  // 触发一次重渲染（点画布空白不该退编辑，这里改用 window resize 触发）
  await ev(`window.dispatchEvent(new Event('resize'))`)
  await sleep(600)
  console.log('重渲染后 value:', JSON.stringify(await ev(`(document.querySelector('textarea')||{}).value`)))
  ws.close()
})().catch(e=>console.log('失败:',e.message))
