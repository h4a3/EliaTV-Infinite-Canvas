const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9242
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'tf-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const dbl=async(x,y)=>{await click(x,y,1);await new Promise(r=>setTimeout(r,70));await click(x,y,2);await new Promise(r=>setTimeout(r,1500))}
 const off=async()=>ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
   const r=n.getBoundingClientRect();const rf=document.querySelector('.react-flow').getBoundingClientRect();
   return Math.round(Math.hypot((r.left+r.width/2)-(rf.left+rf.width/2),(r.top+r.height/2)-(rf.top+rf.height/2)))})()`)

 const cv=await req('POST','/api/canvases',{name:'__tf',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'t1',type:'text',position:{x:200,y:200},data:{title:'',content:'',fileId:null,width:320,height:320,meta:{}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4500))
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await click(150,100); await new Promise(r=>setTimeout(r,800))   // 取消选中
 const pos=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
   const r=n.getBoundingClientRect();const cx=Math.round(r.left+r.width/2),cy=Math.round(r.top+18);
   const el=document.elementFromPoint(cx,cy);
   const attrs={}; for(const a of n.attributes) attrs[a.name]=a.value.slice(0,30);
   return JSON.stringify({cx,cy,el:el?el.tagName.toLowerCase()+'.'+String(el.className||'').split(' ')[0]:'null',
     dataId:n.getAttribute('data-id'), attrs:Object.keys(attrs).join(','),
     命中:!!document.querySelector('.react-flow__node[data-id="t1"]'),
     节点高:Math.round(r.height)})})()`)
 const p=JSON.parse(pos)
 const b4=await off()
 await dbl(p.cx,p.cy)
 const af=await off()
 console.log('诊断:', JSON.stringify(p))
 console.log(`文本节点双击: 中心元素=${p.el} | 偏移 ${b4}px → ${af}px ${af<=12?'✅ 已居中':'❌ 未居中'}`)
 await req('DELETE',`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,150):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
