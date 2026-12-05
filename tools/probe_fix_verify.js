// 验收：① 脚本节点双击后居中 ② 文本对话框中心偏移≈0（左右外扩相等）
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9241
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'fv-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:n})}
 const dbl=async(x,y)=>{await click(x,y,1);await new Promise(r=>setTimeout(r,70));await click(x,y,2);await new Promise(r=>setTimeout(r,1400))}
 const off=async()=>ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
   const r=n.getBoundingClientRect();const rf=document.querySelector('.react-flow').getBoundingClientRect();
   return Math.round(Math.hypot((r.left+r.width/2)-(rf.left+rf.width/2),(r.top+r.height/2)-(rf.top+rf.height/2)))})()`)

 // ── ① 脚本节点双击 ──
 for(const [label,btn] of [['脚本','剧本生成'],['音频','音频生成']]){
   const cv=await req('POST','/api/canvases',{name:'__fv',ratio:'16:9'})
   await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
   await new Promise(r=>setTimeout(r,4200))
   await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
   await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()===${JSON.stringify(btn)}&&!x.disabled);
     if(b){b.click();return 'OK'}return 'NF'})()`)
   await new Promise(r=>setTimeout(r,1500))
   await click(180,110); await new Promise(r=>setTimeout(r,700))
   const pos=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
     const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)})})()`)
   const p=JSON.parse(pos)
   const b4=await off(); await dbl(p.x,p.y); const af=await off()
   console.log(`① ${label} 双击: 偏移 ${b4}px → ${af}px ${af<=12?'✅ 已居中':'❌ 未居中'}`)
   await req('DELETE',`/api/canvases/${cv.id}`)
 }
 // ── ② 文本对话框对齐 ──
 const cv=await req('POST','/api/canvases',{name:'__fv2',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'t1',type:'text',position:{x:200,y:200},data:{title:'',content:'',fileId:null,width:320,height:320,meta:{}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4500))
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 // 点节点左边缘内侧选中（避开中心，避免进编辑态）
 const edge=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
   const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+8),y:Math.round(r.top+r.height/2)})})()`)
 if(edge){const{x,y}=JSON.parse(edge); await click(x,y); await new Promise(r=>setTimeout(r,1400))}
 console.log('② ' + await ev(`(()=>{
   const n=document.querySelector('.react-flow__node'); if(!n) return 'NO_NODE';
   const nr=n.getBoundingClientRect();
   const c=n.querySelector('.node-composer');
   if(!c) return '对话框未渲染（未选中或已进编辑态）';
   const cr=c.getBoundingClientRect();
   const off=Math.round((cr.left+cr.width/2)-(nr.left+nr.width/2));
   return JSON.stringify({节点宽:Math.round(nr.width),对话框宽:Math.round(cr.width),
     中心偏移:off, 左外扩:Math.round(nr.left-cr.left), 右外扩:Math.round(cr.right-nr.right),
     结论: Math.abs(off)<=2?'✅ 居中':'❌ 偏移'})})()`))
 await req('DELETE',`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,150):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
