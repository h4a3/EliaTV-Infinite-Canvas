const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9270
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'w3')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 // 找一张旧画布（flag=0）
 const lst=await req('GET','/api/canvases')
 const old=lst.canvases.find(c=>!c.ws_flag)
 console.log('旧画布:', old.name)
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${old.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await sleep(700)
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(900)
 console.log('① 旧画布里 ③ 的列表:', await ev(`[...document.querySelectorAll('.tl-cv-item')].map(x=>x.innerText.replace(/\\n/g,'')).join(' / ')||'（空）'`))
 // ③ 的 ＋ 建一张
 await ev(`(()=>{const b=document.querySelector('.tl-menu-add');b.click();return 'OK'})()`)
 await sleep(2800)
 const l2=await req('GET','/api/canvases')
 const mine=(l2.canvases||[]).filter(c=>c.ws_flag===1)
 console.log('② 建出来的工作区画布:', mine.map(c=>c.name+' | ws='+JSON.stringify(c.workspace)).join(' , '))
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(900)
 console.log('③ 现在 ③ 的列表:', await ev(`[...document.querySelectorAll('.tl-cv-item')].map(x=>x.innerText.replace(/\\n/g,'')).join(' / ')||'（空）'`))
 // ① 创建新项目 → 里面应是「画布 1」
 await ev(`(()=>{const b=document.querySelector('.tl-trigger');b.click();return 'OK'})()`)
 await sleep(700)
 await ev(`(()=>{const bs=[...document.querySelectorAll('.tl-menu>button')];const b=bs.find(x=>x.innerText.includes('创建新项目'));if(b)b.click();return 'OK'})()`)
 await sleep(3000)
 const l3=await req('GET','/api/canvases')
 const proj=(l3.canvases||[]).filter(c=>c.ws_flag===1 && c.name.startsWith('画布'))
 console.log('④ ①创建新项目 → 项目里的画布:', proj.map(c=>c.name+' | ws='+JSON.stringify(c.workspace)).join(' , ')||'（无）')
 for(const c of [...mine,...proj]) await req('DELETE',`/api/canvases/${c.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
