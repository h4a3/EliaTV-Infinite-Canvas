const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9268
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'d2')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const a1=await req('POST','/api/canvases',{name:'画布 1',ratio:'16:9',workspace:'WSX',in_workspace:true})
 const a2=await req('POST','/api/canvases',{name:'画布 2',ratio:'16:9',workspace:'WSX',in_workspace:true})
 const plain=await req('POST','/api/canvases',{name:'普通画布甲',ratio:'16:9'})   // ws_flag=0 → 应在列表页
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${a1.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await sleep(600)
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(800)
 console.log('① ③列表项:', await ev(`[...document.querySelectorAll('.tl-cv-item')].map(x=>x.innerText.replace(/\\n/g,'')).join(' / ')||'空'`))
 console.log('   每项有删除按钮:', await ev(`document.querySelectorAll('.tl-cv-del').length`))
 // 单张删除：删掉「画布 2」
 await ev(`(()=>{const rows=[...document.querySelectorAll('.tl-cv-row')];const r=rows.find(x=>x.innerText.includes('画布 2'));
   if(!r)return 'NF'; r.querySelector('.tl-cv-del').click(); return 'OK'})()`)
 await sleep(900)
 console.log('② 确认框:', await ev(`(()=>{const m=document.querySelector('.cd-panel, .confirm-panel, [class*=confirm]');return m?m.innerText.replace(/\\n/g,' | ').slice(0,80):(document.body.innerText.includes('删除画布')?'有「删除画布」文案':'NF')})()`))
 await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='确定删除');if(b)b.click();return 'OK'})()`)
 await sleep(1500)
 const lst=await req('GET','/api/canvases')
 const ids=lst.canvases.map(c=>c.id)
 console.log('③ 单张删除后：画布2 还在吗:', ids.includes(a2.id), '| 画布1 还在吗:', ids.includes(a1.id))
 // 列表页
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/t=${Date.now()}`})
 await sleep(4200)
 const pageHas=await ev(`document.body.innerText.includes('画布 1')`)
 console.log('④ 列表页出现「画布 1」(工作区画布):', pageHas, pageHas?'❌ 出现了':'✅ 没出现')
 console.log('   列表页出现「普通画布甲」(普通画布):', await ev(`document.body.innerText.includes('普通画布甲')`))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_del2.png',Buffer.from(shot.data,'base64'))}
 for(const c of [a1,a2,plain]) await req('DELETE',`/api/canvases/${c.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
