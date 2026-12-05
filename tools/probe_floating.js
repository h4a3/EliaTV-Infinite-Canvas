// 验证 AI 对话浮窗：默认尺寸 / 可拖动 / 可拉宽高 / 可收起
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9231
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
const drag=async(send,x,y,dx,dy,n=6)=>{await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
 for(let i=1;i<=n;i++){await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:x+dx*i/n,y:y+dy*i/n,button:'left'});await new Promise(r=>setTimeout(r,60))}
 await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:x+dx,y:y+dy,button:'left',clickCount:1});await new Promise(r=>setTimeout(r,700))}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'float-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const cv=await post('/api/canvases',{name:'__flt',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4500))
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 const A='[...document.querySelectorAll("aside")].find(x=>x.innerText.includes("AI 对话")||x.innerText.includes("DeepSeek"))'
 await ev(`(()=>{const b=document.querySelector('button[title="打开 AI 对话侧边栏"]');if(b)b.click();return 'OK'})()`)
 await new Promise(r=>setTimeout(r,1400))
 const size=async()=>ev(`(()=>{const a=${A};if(!a)return 'NF';const r=a.getBoundingClientRect();
   return JSON.stringify({w:Math.round(r.width*100)/100,h:Math.round(r.height*100)/100,x:Math.round(r.left),y:Math.round(r.top)})})()`)
 const box=async sel=>ev(`(()=>{const a=${A};const e=a.querySelector('${sel}');if(!e)return null;const r=e.getBoundingClientRect();
   return JSON.stringify({x:r.left+r.width/2,y:r.top+r.height/2})})()`)
 console.log('① 默认尺寸:',await size())
 const bar=await box('.cursor-grab'); if(bar){const{x,y}=JSON.parse(bar);await drag(send,x,y,-120,-60)
   console.log('② 拖标题栏后:',await size(),'(位置应变化、尺寸不变)')}
 const wh=await box('.ds-rs-w'); if(wh){const{x,y}=JSON.parse(wh);await drag(send,x,y,90,0)
   console.log('③ 拉宽把手后:',await size(),'(宽度应变)')}
 const hh=await box('.ds-rs-h'); if(hh){const{x,y}=JSON.parse(hh);await drag(send,x,y,0,100)
   console.log('④ 拉高把手后:',await size(),'(高度应变)')}
 await ev(`(()=>{const b=document.querySelector('button[title="收起"]');if(b){b.click();return 'OK'}return 'NF'})()`)
 await new Promise(r=>setTimeout(r,800))
 console.log('⑤ 收起后:',await size(),'(高度应变小)')
 await ev(`(()=>{const b=document.querySelector('button[title="展开"]');if(b){b.click();return 'OK'}return 'NF'})()`)
 await new Promise(r=>setTimeout(r,700))
 console.log('⑥ 展开后:',await size())
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_float.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_float.png')}
 await del(`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,140):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
