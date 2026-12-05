// 查：1) 胶囊顺序 2) 菜单能否展开 3) 展开后是否可见
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9234
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'ord-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const cv=await post('/api/canvases',{name:'__ord',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4500))
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='视频生成'&&!x.disabled);if(b)b.click();return 'ok'})()`)
 await new Promise(r=>setTimeout(r,1300))
 const nb=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;const r=n.getBoundingClientRect();return JSON.stringify({x:r.left+r.width/2,y:r.top+r.height/2})})()`)
 if(nb){const{x,y}=JSON.parse(nb)
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})
   await new Promise(r=>setTimeout(r,1200))}
 console.log('① 当前顺序:',await ev(`(()=>{const f=document.querySelector('.composer-foot');if(!f)return 'NF';
   return [...f.children].map(x=>x.className.split(' ')[0]||x.tagName).join(' → ')})()`))
 console.log('② 点参数胶囊:',await ev(`(()=>{const b=document.querySelector('.vid-sum');if(!b)return 'NF';b.click();return 'OK'})()`))
 await new Promise(r=>setTimeout(r,800))
 console.log('   面板在DOM:',await ev(`!!document.querySelector('.vid-param')`))
 console.log('   面板位置:',await ev(`(()=>{const p=document.querySelector('.vid-param');if(!p)return 'NF';
   const r=p.getBoundingClientRect();const v=window.innerHeight;
   return JSON.stringify({top:Math.round(r.top),bottom:Math.round(r.bottom),vh:v,溢出:r.top<0?'上方出屏':(r.bottom>v?'下方出屏':'OK')})})()`))
 console.log('   面板 z-index/定位:',await ev(`(()=>{const p=document.querySelector('.vid-param');if(!p)return'NF';
   const cs=getComputedStyle(p);return cs.position+' z='+cs.zIndex+' overflow='+cs.overflow})()`))
 console.log('③ 点模式胶囊:',await ev(`(()=>{const b=document.querySelector('.vid-mode-cap');if(!b)return 'NF';b.click();return 'OK'})()`))
 await new Promise(r=>setTimeout(r,800))
 console.log('   模式菜单在DOM:',await ev(`!!document.querySelector('.vid-mode')`))
 console.log('   模式菜单位置:',await ev(`(()=>{const p=document.querySelector('.vid-mode');if(!p)return'NF';
   const r=p.getBoundingClientRect();return JSON.stringify({top:Math.round(r.top),h:Math.round(r.height),vh:window.innerHeight,溢出:r.top<0?'出屏':'OK'})})()`))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_order.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_order.png')}
 await del(`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,160):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
