const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9275
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'np2')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const seed=await req('POST','/api/canvases',{name:'种子',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${seed.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await sleep(600)
 // ① 创建新项目（第一次）
 for (const round of [1,2]) {
   await ev(`(()=>{const b=document.querySelector('.tl-trigger');b.click();return 'OK'})()`)
   await sleep(700)
   await ev(`(()=>{const bs=[...document.querySelectorAll('.tl-menu>button')];const b=bs.find(x=>x.innerText.includes('创建新项目'));if(b)b.click();return 'OK'})()`)
   await sleep(3200)
   const l=await req('GET','/api/canvases')
   const mine=(l.canvases||[]).filter(c=>c.ws_flag===1)
   console.log(`第${round}次新建后，功能2=`, JSON.stringify(await ev(`(document.querySelectorAll('.tl-cap')[0]?.querySelectorAll('.tl-name')[0]||{}).innerText||'NF'`)))
   console.log(`         功能3=`, JSON.stringify(await ev(`(document.querySelectorAll('.tl-cap')[0]?.querySelectorAll('.tl-name')[1]||{}).innerText||'NF'`)))
   console.log('         库里工作区画布:', mine.map(c=>`${c.name}|ws=${JSON.stringify(c.workspace)}|flag=${c.ws_flag}`).join(' , '))
   await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
   await sleep(800)
   console.log('         ③ 的列表:', await ev(`[...document.querySelectorAll('.tl-cv-item')].map(x=>x.innerText.replace(/\\n/g,'')).join(' / ')||'（空）'`))
 }
 console.log('--- 老画布(flag=0)里的③ ---')
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${seed.id}?t=${Date.now()}`})
 await sleep(4000)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await sleep(600)
 await ev(`(()=>{const n=[...document.querySelectorAll('.node-title-text')][0];if(n)n.click();return 'OK'})()`)
 await sleep(900)
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(900)
 console.log('   ③ 的列表:', await ev(`[...document.querySelectorAll('.tl-cv-item')].map(x=>x.innerText.replace(/\\n/g,'')).join(' / ')||'（空）'`))
 const l=await req('GET','/api/canvases')
 const mine=(l.canvases||[]).filter(c=>c.ws_flag===1)
 for(const c of [...mine, seed]) await req('DELETE',`/api/canvases/${c.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
