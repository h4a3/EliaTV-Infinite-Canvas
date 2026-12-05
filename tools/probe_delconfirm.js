// ① 有内容的节点删除 → 弹确认；取消不删；确定才删 ② 空节点删除 → 不弹
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9251
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'dc-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
 for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
 const WS=require('ws');const t=(await getJSON('/json/list')).find(x=>x.type==='page')
 const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
 let id=0;const pend=new Map();const errs=[]
 const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
 await new Promise(r=>ws.on('open',r))
 ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return}
  if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id);return}
  if(m.method==='Runtime.exceptionThrown')errs.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text)})
 await send('Runtime.enable');await send('Page.enable')
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 const click=async(x,y)=>{
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})}

 async function run(label, content){
   const cv=await req('POST','/api/canvases',{name:'__dc',ratio:'16:9'})
   const g=await req('GET',`/api/canvases/${cv.id}/graph`)
   await req('PUT',`/api/canvases/${cv.id}/graph`,{
     nodes:[{id:'n1',type:'text',position:{x:300,y:260},data:{title:'',content,width:320,height:320,meta:{}}}],
     edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
   await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
   await sleep(4300)
   await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
   // 选中
   const tb=await ev(`(()=>{const e=document.querySelector('.node-title-text')||document.querySelector('.node-title');if(!e)return null;
     const r=e.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)})})()`)
   const p1=JSON.parse(tb); await click(p1.x,p1.y); await sleep(1100)
   const before=await ev(`document.querySelectorAll('.react-flow__node').length`)
   // 点删除按钮
   await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Delete',code:'Delete',windowsVirtualKeyCode:46,nativeVirtualKeyCode:46})
   await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Delete',code:'Delete',windowsVirtualKeyCode:46,nativeVirtualKeyCode:46})
   const del='Delete键'
   await sleep(900)
   const dlg=await ev(`(()=>{const d=[...document.querySelectorAll('div')].find(x=>x.className&&String(x.className).includes('confirm'));
     return JSON.stringify({弹窗:!!d, 文案:document.body.innerText.includes('该节点包含已生成的内容')})})()`)
   const afterClick=await ev(`document.querySelectorAll('.react-flow__node').length`)
   const shot=await send('Page.captureScreenshot',{format:'png'})
   if(shot?.data){require('fs').writeFileSync(`E:/EliaTV-Infinite-Canvas/data/logs/probe_del_${label}.png`,Buffer.from(shot.data,'base64'))}
   let msg=`${label}: 删除按钮=${del} → 确认弹窗=${dlg} → 点完节点数 ${before}→${afterClick}`
   if(await ev(`document.body.innerText.includes('该节点包含已生成的内容')`)){
     // 先点取消
     await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='取消');if(b){b.click();return 'OK'}return 'NF'})()`)
     await sleep(700)
     const afterCancel=await ev(`document.querySelectorAll('.react-flow__node').length`)
     msg+=` | 取消后=${afterCancel}`
     // 再点删除 → 确定
     await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Delete',code:'Delete',windowsVirtualKeyCode:46,nativeVirtualKeyCode:46})
     await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Delete',code:'Delete',windowsVirtualKeyCode:46,nativeVirtualKeyCode:46})
     await sleep(800)
     await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='确定删除');if(b){b.click();return 'OK'}return 'NF'})()`)
     await sleep(900)
     const afterOk=await ev(`document.querySelectorAll('.react-flow__node').length`)
     msg+=` | 确定后=${afterOk}`
   }
   console.log(msg)
   await req('DELETE',`/api/canvases/${cv.id}`)
 }
 await run('有内容节点','这是一段已经生成好的文本内容，用来触发删除确认。')
 await run('空节点','')
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,160):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
