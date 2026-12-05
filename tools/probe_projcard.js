const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9274
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'pc')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 // 造一个项目：两张画布
 const WS1='未命名工作区 99'
 const c1=await req('POST','/api/canvases',{name:'画布 1',ratio:'16:9',workspace:WS1,in_workspace:true})
 const c2=await req('POST','/api/canvases',{name:'画布 2',ratio:'16:9',workspace:WS1,in_workspace:true})
 // 首页
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/t=${Date.now()}`})
 await sleep(4500)
 console.log('① 首页最近项目卡片标题:', await ev(`[...document.querySelectorAll('.lbv-pcard-info b')].map(x=>x.innerText).join(' | ')`))
 console.log('   含「未命名工作区 99」:', await ev(`document.body.innerText.includes('未命名工作区 99')`))
 console.log('   含「画布 2」(不该出现):', await ev(`document.body.innerText.includes('画布 2')`))
 console.log('② 全部项目页卡片:', await ev(`(()=>{const n=[...document.querySelectorAll('*')].find(x=>x.children.length===0&&x.textContent==='全部项目');if(n)n.click();return 'OK'})()`))
 await sleep(1600)
 console.log('   卡片标题:', await ev(`[...document.querySelectorAll('.lbv-proj-card b')].map(x=>x.innerText).slice(0,6).join(' | ')`))
 // 点项目卡片 → 应打开画布 1
 const before=await ev(`location.hash`)
 await ev(`(()=>{const c=[...document.querySelectorAll('.lbv-proj-card,.lbv-pcard')].find(x=>x.innerText.includes('未命名工作区 99'));if(!c)return 'NF';c.click();return 'OK'})()`)
 await sleep(3000)
 console.log('③ 点击项目卡片后 hash:', await ev(`location.hash`), '| 应为画布1的 id:', c1.id)
 console.log('   功能3(画布名):', JSON.stringify(await ev(`(document.querySelectorAll('.tl-cap')[0]?.querySelectorAll('.tl-name')[1]||{}).innerText||'NF'`)))
 const shot=await send('Page.captureScreenshot',{format:'png',clip:{x:0,y:0,width:700,height:300,scale:2}})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_projcard.png',Buffer.from(shot.data,'base64'));console.log('截图 OK')}
 for(const c of [c1,c2]) await req('DELETE',`/api/canvases/${c.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
