const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9281
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'cl')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
 for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
 const WS=require('ws');const t=(await getJSON('/json/list')).find(x=>x.type==='page')
 const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
 let id=0;const pend=new Map()
 const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
 await new Promise(r=>ws.on('open',r))
 ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return}
  if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
 await send('Runtime.enable');await send('Page.enable')
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
 const cv=list.canvases.find(c=>c.node_count>0)||list.canvases[0]
 console.log('打开画布:', cv.name, cv.id)
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}`})
 await sleep(6000)
 console.log('hash:', await ev('location.hash'))
 console.log(await ev(`(()=>{const q=(s)=>document.querySelector(s);
   const m=q('.tl-mark');
   if(!m) return '胶囊标志：没找到 .tl-mark';
   const svg=m.querySelector('svg');
   const r=m.getBoundingClientRect();
   return ['胶囊标志: '+(svg?'内联SVG ✅':'❌ 不是 SVG'),
     '尺寸: '+Math.round(r.width)+'x'+Math.round(r.height),
     '胶囊整体: '+(q('.tl-cap')?('存在 w='+Math.round(q('.tl-cap').getBoundingClientRect().width)):'无')].join('\\n')})()`))
 const s=await send('Page.captureScreenshot',{format:'png',clip:{x:0,y:0,width:340,height:70,scale:3}})
 if(s?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/capsule-logo.png',Buffer.from(s.data,'base64'));console.log('截图 OK')}
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
