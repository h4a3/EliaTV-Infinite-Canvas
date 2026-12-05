// 验证：顶栏无 DeepSeek、Dock 最右蓝按钮点开 AI 对话侧栏
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9229
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'dock-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const cv=await post('/api/canvases',{name:'__dock',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4500))
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 console.log('① 顶栏文本:',String(await ev(`(document.querySelector('.react-flow')&&document.body.innerText.split('\\n').slice(0,4).join(' | '))||''`)).slice(0,120))
 console.log('② 顶栏含 DeepSeek:',await ev(`!!document.querySelector('.tb-block')&&[...document.querySelectorAll('.tb-block')].some(b=>b.innerText.includes('DeepSeek'))`))
 const clicked=await ev(`(()=>{const b=document.querySelector('.dock-btn.rounded-full,button[title="打开 AI 对话侧边栏"]');if(!b)return 'NOT_FOUND';b.click();return 'CLICKED'})()`)
 await new Promise(r=>setTimeout(r,1500))
 console.log('③ 点 Dock 蓝按钮:',clicked)
 console.log('④ 侧栏宽度:',await ev(`(()=>{const a=[...document.querySelectorAll('aside')].find(x=>x.innerText.includes('DeepSeek Agent'));
   return a?Math.round(a.getBoundingClientRect().width*100)/100:'NOT_FOUND'})()`))
 console.log('⑤ 占满高度:',await ev(`(()=>{const a=[...document.querySelectorAll('aside')].find(x=>x.innerText.includes('DeepSeek Agent'));
   if(!a)return 'NF';const r=a.getBoundingClientRect();const wrap=document.querySelector('.react-flow')?.parentElement;
   return Math.round(r.height)+'px / 容器 '+Math.round(wrap?wrap.getBoundingClientRect().height:0)+'px'})()`))
 console.log('⑥ 有拖拽把手:',await ev(`!!document.querySelector('.ds-resize-handle')`))
 console.log('⑦ 有关闭按钮:',await ev(`!![...document.querySelectorAll('button')].find(b=>(b.title||'')==='关闭 AI 对话')`))
 const rh=await ev(`(()=>{const h=document.querySelector('.ds-resize-handle');if(!h)return null;const r=h.getBoundingClientRect();return JSON.stringify({x:r.left+r.width/2,y:r.top+r.height/2})})()`)
 if(rh){const {x,y}=JSON.parse(rh)
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   for(let i=1;i<=6;i++){await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:x-i*22,y:y,button:'left'});await new Promise(r=>setTimeout(r,60))}
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:x-132,y:y,button:'left',clickCount:1})
   await new Promise(r=>setTimeout(r,800))
   console.log('⑧ 拖把手后宽度:',await ev(`(()=>{const a=[...document.querySelectorAll('aside')].find(x=>x.innerText.includes('DeepSeek Agent'));
     return a?Math.round(a.getBoundingClientRect().width*100)/100:'NF'})()`))
 }
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_dock.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_dock.png')}
 await del(`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,140):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
