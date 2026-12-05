const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9240
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'al2-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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

 const cv=await req('POST','/api/canvases',{name:'__al2',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'t1',type:'text',position:{x:180,y:180},data:{title:'',content:'这是一段有内容的文本，用来确认有内容时仍然居中对齐。',fileId:null,width:320,height:320,meta:{touched:true}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision ?? null })

 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4500))
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 // 选中节点
 const nb=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
   const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+18)})})()`)
 if(nb){const{x,y}=JSON.parse(nb)
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})
   await new Promise(r=>setTimeout(r,1300))}
 console.log(await ev(`(()=>{
   const n=document.querySelector('.react-flow__node'); if(!n) return 'NO_NODE';
   const nr=n.getBoundingClientRect();
   const o={节点:{宽:Math.round(nr.width),高:Math.round(nr.height),中心X:Math.round(nr.left+nr.width/2)}};
   const c=n.querySelector('.node-composer');
   if(!c){o.对话框='未渲染'; return JSON.stringify(o,null,1)}
   const cr=c.getBoundingClientRect();
   o.对话框={宽:Math.round(cr.width),中心X:Math.round(cr.left+cr.width/2)};
   o.中心偏移=Math.round((cr.left+cr.width/2)-(nr.left+nr.width/2));
   o.左外扩=Math.round(nr.left-cr.left); o.右外扩=Math.round(cr.right-nr.right);
   o.classList=c.className;
   const ta=c.querySelector('textarea');
   if(ta){const cs=getComputedStyle(ta);const tr=ta.getBoundingClientRect();
     o.textarea={宽:Math.round(tr.width),高:Math.round(tr.height),
       textAlign:cs.textAlign, 有内容:!!ta.value.trim(), padding:cs.padding,
       结论: cs.textAlign==='left'?'✅ 提示文字左对齐':'❌ 仍在居中'}}
   return JSON.stringify(o,null,1)})()`))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_align3.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_align3.png')}
 await req('DELETE',`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,150):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
