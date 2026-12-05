const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9257
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'sh2')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const cv=await req('POST','/api/canvases',{name:'__sh2',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'s1',type:'script',position:{x:420,y:200},data:{title:'',content:'',width:320,height:320,meta:{}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await ev(`(()=>{const b=[...document.querySelectorAll('.try-item')].find(x=>x.innerText.includes('剧本生成分镜脚本'));if(b)b.click();return 'OK'})()`)
 await sleep(1600)
 console.log('文本节点:', await ev(`(()=>{const t=[...document.querySelectorAll('.react-flow__node')].find(n=>n.className.includes('text'));
   return t?JSON.stringify({标题:(t.querySelector('.node-title-text')||{}).innerText||'', 有正文:(t.innerText||'').includes('雾港'):false,
     空态卡片:!!t.querySelector('.node-empty')}):'NF'})()`))
 console.log('输入框内容长度:', await ev(`(()=>{const t=document.querySelector('.sc-ta');return t?t.value.length:0})()`))
 console.log('输入框对齐:', await ev(`(()=>{const t=document.querySelector('.sc-ta');return t?getComputedStyle(t).textAlign:'NF'})()`))
 console.log('文本节点对齐:', await ev(`(()=>{const t=[...document.querySelectorAll('.react-flow__node')].find(n=>n.className.includes('text'));
   const b=t&&t.querySelector('.node-body'); return b?getComputedStyle(b).textAlign:'NF'})()`))
 console.log('连线样式:', await ev(`(()=>{const e=document.querySelector('.react-flow__edge-path');return e?String(e.getAttribute('class')||'(无class)'):'NF'})()`))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_shot2.png',Buffer.from(shot.data,'base64'));console.log('截图 OK')}
 await req('DELETE',`/api/canvases/${cv.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
