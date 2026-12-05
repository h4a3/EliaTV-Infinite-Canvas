// 验四类节点（文本/图片/视频/脚本）标题双击 → 重命名生效
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9248
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'rn-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const dbl=async(x,y)=>{await click(x,y,1);await new Promise(r=>setTimeout(r,70));await click(x,y,2);await new Promise(r=>setTimeout(r,700))}

 const cases=[
   ['文本','text',{content:'',width:320,height:320}],
   ['图片','image',{content:'',fileId:null,width:580,height:320}],
   ['视频','video',{content:'',fileId:null,width:580,height:320}],
   ['脚本','script',{content:'',width:320,height:320}],
   ['音频','audio',{content:'',width:320,height:320}],
 ]
 for(const [label,type,extra] of cases){
   const cv=await req('POST','/api/canvases',{name:'__rn',ratio:'16:9'})
   const g=await req('GET',`/api/canvases/${cv.id}/graph`)
   await req('PUT',`/api/canvases/${cv.id}/graph`,{
     nodes:[{id:'n1',type,position:{x:240,y:200},data:{title:'',...extra,meta:{}}}],
     edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
   await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
   await new Promise(r=>setTimeout(r,4200))
   await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
   const tb=await ev(`(()=>{const e=document.querySelector('.node-title-text');if(!e)return null;
     const r=e.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2),
       文案:e.innerText.trim()})})()`)
   if(!tb){console.log(`${label}: ❌ 找不到标题`); await req('DELETE',`/api/canvases/${cv.id}`); continue}
   const o=JSON.parse(tb)
   await dbl(o.x,o.y)
   const hasInput=await ev(`!!document.querySelector('.node-title-input')`)
   await ev(`(()=>{const i=document.querySelector('.node-title-input');if(!i)return 'NF';
     const s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
     s.call(i,'${label}自定义名'); i.dispatchEvent(new Event('input',{bubbles:true})); return 'OK'})()`)
   await new Promise(r=>setTimeout(r,250))
   await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,nativeVirtualKeyCode:13})
   await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,nativeVirtualKeyCode:13})
   await new Promise(r=>setTimeout(r,1100))
   const after=await ev(`(()=>{const e=document.querySelector('.node-title-text');return e?e.innerText.trim():'NF'})()`)
   const expect = label + '自定义名'
   console.log(`${label}: 原标题「${o.文案}」→ 输入框=${hasInput} → 改名后「${after}」 ${after===expect?'✅':'❌'}`)
   await req('DELETE',`/api/canvases/${cv.id}`)
 }
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,160):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
