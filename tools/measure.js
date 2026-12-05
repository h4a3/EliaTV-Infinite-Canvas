// 量当前浮窗各元素的实际尺寸，便于和 LibTV 参考图逐项对比
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9232
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'meas-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
 for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await new Promise(r=>setTimeout(r,250))}}
 const WS=require('ws');const t=(await getJSON('/json/list')).find(x=>x.type==='page')
 const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
 let id=0;const pend=new Map()
 const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
 await new Promise(r=>ws.on('open',r))
 ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return}
  if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
 await send('Runtime.enable');await send('Page.enable')
 const cv=await post('/api/canvases',{name:'__meas',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4500))
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 await ev(`(()=>{const b=document.querySelector('button[title="打开 AI 对话侧边栏"]');if(b)b.click();return 'OK'})()`)
 await new Promise(r=>setTimeout(r,1400))
 console.log(await ev(`(()=>{
   const a=[...document.querySelectorAll('aside')].find(x=>x.innerText.includes('AI 对话'));
   if(!a) return 'NF';
   const px=n=>Math.round(n*100)/100;
   const box=e=>{const r=e.getBoundingClientRect();return px(r.width)+'×'+px(r.height)};
   const fs=e=>getComputedStyle(e).fontSize;
   const o={};
   o['浮窗']=box(a);
   o['圆角']=getComputedStyle(a).borderRadius;
   const head=a.querySelector('.cursor-grab'); if(head){o['标题栏']=box(head);o['标题字号']=fs(head.querySelector('span'))}
   const av=a.querySelector('.ds-avatar'); if(av)o['头像']=box(av);
   const h3=a.querySelector('h3'); if(h3){o['标题文案']=h3.innerText.trim();o['标题字号']=fs(h3)}
   const sk=a.querySelectorAll('.ds-skill');
   if(sk.length){o['Skill行']=box(sk[0]);o['Skill字号']=fs(sk[0]);
     const gap=getComputedStyle(sk[0].parentElement).rowGap; o['Skill行距']=gap}
   const nt=a.querySelector('.ds-notify-btn');
   const notify=nt&&nt.parentElement; if(notify){o['通知条']=box(notify);o['通知字号']=fs(notify)}
   const ta=a.querySelector('textarea'); if(ta){o['输入框']=box(ta);o['输入字号']=fs(ta)}
   const ico=a.querySelectorAll('.ds-ico');
   if(ico.length)o['标题图标']=box(ico[0]);
   return JSON.stringify(o,null,1)})()`))
 await del(`/api/canvases/${cv.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
