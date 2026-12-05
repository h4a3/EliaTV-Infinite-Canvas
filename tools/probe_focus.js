// 实测：文本/音频/脚本节点双击中心 → 视口是否 zoom+居中（对比图片节点作对照）
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9236
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'fc-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const vp=async()=>ev(`(()=>{const v=document.querySelector('.react-flow__viewport');
   if(!v)return 'NF';const s=getComputedStyle(v).transform;return s})()`)
 const dbl=async(x,y)=>{
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:2})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:2})
   await new Promise(r=>setTimeout(r,1200))}

 const cases=[['文本','文本生成'],['图片','图片生成'],['音频','音频生成'],['脚本','剧本生成']]
 for(const [label,btnText] of cases){
   const cv=await post('/api/canvases',{name:'__fc',ratio:'16:9'})
   await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
   await new Promise(r=>setTimeout(r,4200))
   await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
   const made=await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()===${JSON.stringify(btnText)}&&!x.disabled);
     if(!b)return 'NF'; b.click(); return 'OK'})()`)
   await new Promise(r=>setTimeout(r,1400))
   // 取消选中（点画布空白）→ 模拟用户第一次双击
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x:200,y:120,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:200,y:120,button:'left',clickCount:1})
   await new Promise(r=>setTimeout(r,600))
   const before=await vp()
   const center=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
     const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2),
       空态区:!!n.querySelector('.node-empty')||!!n.querySelector('[class*=empty]')})})()`)
   if(!center){console.log(`${label}: 节点创建失败(${made})`);await del(`/api/canvases/${cv.id}`);continue}
   const c=JSON.parse(center)
   await dbl(c.x,c.y)
   const after=await vp()
   const ok = before!==after
   console.log(`${label}: 创建=${made} 有空态区=${c.空态区} 双击中心(${c.x},${c.y}) → ${ok?'✅ 视口已变':'❌ 无变化'}`)
   if(!ok) console.log(`    before=${String(before).slice(0,60)}\n    after =${String(after).slice(0,60)}`)
   await del(`/api/canvases/${cv.id}`)
 }
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,150):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
