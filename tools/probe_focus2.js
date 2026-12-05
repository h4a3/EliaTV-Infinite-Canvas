// 精确诊断：节点中心点上是哪个元素？双击后 zoom 是否真的变成 1.71/2.0？
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9237
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'fc2-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const zoom=async()=>{
   const v=await ev(`(()=>{const el=document.querySelector('.react-flow__viewport');
     if(!el)return null;const m=new DOMMatrixReadOnly(getComputedStyle(el).transform);return Math.round(m.a*1000)/1000})()`)
   return v
 }
 const click=async(x,y,n=1)=>{
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:n})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:n})
 }
 const dbl=async(x,y)=>{ await click(x,y,1); await new Promise(r=>setTimeout(r,60)); await click(x,y,2); await new Promise(r=>setTimeout(r,1300)) }

 const cases=[
   ['图片','图片生成',null],
   ['音频','音频生成',null],
   ['脚本','剧本生成',null],
   ['文本',null,'文本'],   // 文本要从右键/双击菜单建
 ]
 for(const [label,btnText,menuLabel] of cases){
   const cv=await post('/api/canvases',{name:'__fc2',ratio:'16:9'})
   await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
   await new Promise(r=>setTimeout(r,4200))
   await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
   let made='OK'
   if(btnText){
     made=await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()===${JSON.stringify(btnText)}&&!x.disabled);
       if(!b)return 'NF'; b.click(); return 'OK'})()`)
   } else {
     // 双击画布空白 → 菜单 → 选「文本」
     await dbl(700,300)
     await new Promise(r=>setTimeout(r,900))
     made=await ev(`(()=>{const it=[...document.querySelectorAll('button,div[role=menuitem],li')]
       .find(x=>(x.innerText||'').trim()===${JSON.stringify(menuLabel)}&&x.offsetHeight>0);
       if(!it)return 'NF'; it.click(); return 'OK'})()`)
   }
   await new Promise(r=>setTimeout(r,1500))
   // 点空白取消选中
   await click(180,110)
   await new Promise(r=>setTimeout(r,700))
   const z0=await zoom()
   const info=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
     const r=n.getBoundingClientRect();const cx=Math.round(r.left+r.width/2),cy=Math.round(r.top+r.height/2);
     const el=document.elementFromPoint(cx,cy);
     const desc=el?(el.tagName.toLowerCase()+'.'+String(el.className||'').split(' ').slice(0,3).join('.')):'null';
     const inEmpty=!!(el&&el.closest('.node-empty'));
     const inBtn=!!(el&&el.closest('button'));
     const inTitle=!!(el&&el.closest('.node-title'));
     return JSON.stringify({cx,cy,desc,w:Math.round(r.width),h:Math.round(r.height),inEmpty,inBtn,inTitle})})()`)
   if(!info){console.log(`${label}: 创建失败(${made})`);await del(`/api/canvases/${cv.id}`);continue}
   const o=JSON.parse(info)
   await dbl(o.cx,o.cy)
   const z1=await zoom()
   console.log(`${label}: 建=${made} zoom ${z0}→${z1} ${z1!==z0?'✅':'❌'} | 中心元素=${o.desc} | empty=${o.inEmpty} btn=${o.inBtn} title=${o.inTitle}`)
   await del(`/api/canvases/${cv.id}`)
 }
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,150):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
