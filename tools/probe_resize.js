// 验证：选中节点后出现缩放把手，拖动后节点尺寸真的变了。
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9230
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'rsz-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
 for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await new Promise(r=>setTimeout(r,250))}}
 const WS=require('ws');const t=(await getJSON('/json/list')).find(x=>x.type==='page')
 const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
 let id=0;const pend=new Map();const errs=[]
 const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
 await new Promise(r=>ws.on('open',r))
 ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return}
  if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id);return}
  if(m.method==='Runtime.exceptionThrown')errs.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text)})
 await send('Runtime.enable');await send('Page.enable')
 const cv=await post('/api/canvases',{name:'__rsz',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4500))
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}

 // 建一个图片节点
 await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='图片生成'&&!x.disabled);if(b){b.click();return 'OK'}return 'NF'})()`)
 await new Promise(r=>setTimeout(r,1400))
 console.log('节点数:', await ev(`document.querySelectorAll('.react-flow__node').length`))
 console.log('未选中时把手数:', await ev(`document.querySelectorAll('.node-resize-handle').length`))

 // 用 CDP 真实鼠标点击选中节点中心
 const nb=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
   const r=n.getBoundingClientRect();return JSON.stringify({x:r.left+r.width/2,y:r.top+24})})()`)
 if(nb){const {x,y}=JSON.parse(nb)
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})}
 await new Promise(r=>setTimeout(r,1200))
 console.log('选中后把手数:', await ev(`document.querySelectorAll('.node-resize-handle').length`))
 console.log('选中后把手可见:', await ev(`(()=>{const h=document.querySelector('.node-resize-handle');
   return h?getComputedStyle(h).opacity:'none'})()`))

 const before=await ev(`(()=>{const n=document.querySelector('.react-flow__node');const s=n.style;return (s.width||'')+'x'+(s.height||'')})()`)
 console.log('缩放前尺寸:', before)

 // 拖右下角把手（用 CDP 真实鼠标事件，走 pointer 流程）
 const box=await ev(`(()=>{const hs=[...document.querySelectorAll('.node-resize-handle')];
   const h=hs[hs.length-1]; if(!h) return null; const r=h.getBoundingClientRect();
   return JSON.stringify({x:r.left+r.width/2, y:r.top+r.height/2})})()`)
 if(box){
   const {x,y}=JSON.parse(box)
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   for(let i=1;i<=8;i++){
     await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:x+i*20,y:y+i*14,button:'left'})
     await new Promise(r=>setTimeout(r,60))
   }
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:x+160,y:y+112,button:'left',clickCount:1})
   await new Promise(r=>setTimeout(r,1000))
   const after=await ev(`(()=>{const n=document.querySelector('.react-flow__node');const s=n.style;return (s.width||'')+'x'+(s.height||'')})()`)
   console.log('缩放后尺寸:', after, before!==after?'✅ 尺寸已变':'❌ 未变化')
 }
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_resize.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_resize.png')}
 await del(`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,140):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
