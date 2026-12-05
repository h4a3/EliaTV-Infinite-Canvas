// 抓 /api/deepseek/chat 的请求体，确认 use_skill / skill_paths / skill_mode 真的发了
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9254
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'sr-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
 for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
 const WS=require('ws');const t=(await getJSON('/json/list')).find(x=>x.type==='page')
 const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
 let id=0;const pend=new Map();const errs=[];let captured=null
 const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
 await new Promise(r=>ws.on('open',r))
 ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return}
  if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id);return}
  if(m.method==='Network.requestWillBeSent'){
    const r0=m.params.request
    if(String(r0.url).includes('/api/deepseek/chat') && r0.postData) captured=r0.postData
  }
  if(m.method==='Runtime.exceptionThrown')errs.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text)})
 await send('Runtime.enable');await send('Page.enable');await send('Network.enable')
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 const click=async(x,y)=>{
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})}

 const cv=await req('POST','/api/canvases',{name:'__sr',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'s1',type:'script',position:{x:300,y:260},
     data:{title:'',content:'',width:320,height:320,meta:{genScriptPrompt:'雨夜，码头仓库外。'}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 const tb=await ev(`(()=>{const e=document.querySelector('.node-title-text')||document.querySelector('.node-title');if(!e)return null;
   const r=e.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)})})()`)
 const p1=JSON.parse(tb); await click(p1.x,p1.y); await sleep(1200)
 // 选技能
 await ev(`(()=>{const b=document.querySelector('.sc-skill');if(b)b.click();return 'OK'})()`)
 await sleep(1200)
 console.log('选中:', await ev(`(()=>{const it=[...document.querySelectorAll('.sk-item')];if(!it.length)return 'NF';it[0].click();return it[0].innerText.split('\\\\n')[0]})()`))
 await sleep(700)
 // 生成
 await ev(`(()=>{const b=document.querySelector('.sc-send');if(b)b.click();return 'OK'})()`)
 for(let i=0;i<30 && !captured;i++) await sleep(700)
 if(captured){
   const b=JSON.parse(captured)
   console.log('请求体字段:', JSON.stringify({use_skill:b.use_skill, skill_paths:b.skill_paths, skill_mode:b.skill_mode, model:b.model||'(默认)'}))
   console.log('提示词是否含拆镜规则:', String(b.prompt||'').includes('拆镜硬规则'))
 } else console.log('❌ 没抓到请求')
 await sleep(1500)
 await req('DELETE',`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,120):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
