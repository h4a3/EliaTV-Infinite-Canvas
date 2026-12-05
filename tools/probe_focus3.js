// 判据：双击后「节点中心」与「视口中心」的距离是否收敛到 ~0（= 真的居中了）
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9238
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'fc3-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 const click=async(x,y,n=1)=>{
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:n})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:n})
 }
 // 节点中心 vs 视口中心 的偏移（px）
 const off=async()=>ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
   const r=n.getBoundingClientRect();const rf=document.querySelector('.react-flow').getBoundingClientRect();
   const dx=Math.round((r.left+r.width/2)-(rf.left+rf.width/2));
   const dy=Math.round((r.top+r.height/2)-(rf.top+rf.height/2));
   return Math.round(Math.hypot(dx,dy))})()`)
 const dbl=async(x,y)=>{ await click(x,y,1); await new Promise(r=>setTimeout(r,80)); await click(x,y,2); await new Promise(r=>setTimeout(r,1400)) }

 for(const [label,btn] of [['图片','图片生成'],['音频','音频生成'],['脚本','剧本生成']]){
  for(const mode of ['未选中','已选中']){
   const cv=await post('/api/canvases',{name:'__fc3',ratio:'16:9'})
   await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
   await new Promise(r=>setTimeout(r,4200))
   await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
   const made=await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()===${JSON.stringify(btn)}&&!x.disabled);
     if(!b)return 'NF'; b.click(); return 'OK'})()`)
   await new Promise(r=>setTimeout(r,1500))
   if(mode==='未选中'){ await click(180,110); await new Promise(r=>setTimeout(r,700)) }
   const pos=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
     const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2),
       sel:n.className.includes('selected')})})()`)
   if(!pos){console.log(`${label}/${mode}: 建失败(${made})`);await del(`/api/canvases/${cv.id}`);continue}
   const p=JSON.parse(pos)
   const before=await off()
   await dbl(p.x,p.y)
   const after=await off()
   const ok = after!==null && after<=12
   console.log(`${label}/${mode}(sel=${p.sel}): 偏移 ${before}px → ${after}px ${ok?'✅ 已居中':'❌ 未居中'}`)
   await del(`/api/canvases/${cv.id}`)
  }
 }
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,150):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
