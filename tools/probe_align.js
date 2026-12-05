// 量：文本节点 & 对话框(node-composer) 的实际几何，判断是否水平居中
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9239
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'al-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const cv=await post('/api/canvases',{name:'__al',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4200))
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 // 双击画布空白 → 菜单 → 文本
 await click(700,300,1); await new Promise(r=>setTimeout(r,80)); await click(700,300,2)
 await new Promise(r=>setTimeout(r,1000))
 console.log('菜单文本项:',await ev(`(()=>{const it=[...document.querySelectorAll('button,div,li')]
   .filter(x=>(x.innerText||'').trim()==='文本'&&x.offsetHeight>0);return it.length})()`))
 const made=await ev(`(()=>{const it=[...document.querySelectorAll('button,div,li')]
   .filter(x=>(x.innerText||'').trim()==='文本'&&x.offsetHeight>0)[0];
   if(!it)return 'NF'; it.click(); return 'OK'})()`)
 await new Promise(r=>setTimeout(r,1600))
 console.log('文本节点创建:',made)
 console.log(await ev(`(()=>{
   const n=document.querySelector('.react-flow__node'); if(!n) return 'NO_NODE';
   const nr=n.getBoundingClientRect();
   const c=n.querySelector('.node-composer');
   const o={节点宽:Math.round(nr.width), 节点中心X:Math.round(nr.left+nr.width/2)};
   if(c){const cr=c.getBoundingClientRect();
     o.对话框宽=Math.round(cr.width); o.对话框中心X=Math.round(cr.left+cr.width/2);
     o.偏移=Math.round((cr.left+cr.width/2)-(nr.left+nr.width/2));
     o.左外扩=Math.round(nr.left-cr.left); o.右外扩=Math.round(cr.right-nr.right);
     const ta=c.querySelector('textarea');
     if(ta){const cs=getComputedStyle(ta);
       o.textarea={宽度:Math.round(ta.getBoundingClientRect().width),textAlign:cs.textAlign,padding:cs.padding,height:Math.round(ta.getBoundingClientRect().height)}}
     const wrap=c.querySelector('.text-composer-body,.ag-ta');
     if(wrap){o.body结构=wrap.className}
   } else o.对话框='未显示(未选中)';
   return JSON.stringify(o,null,1)})()`))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_align.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_align.png')}
 await del(`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,150):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
