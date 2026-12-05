const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9244
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'pl-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 await send('Page.navigate',{url:'http://127.0.0.1:8100/'})
 await new Promise(r=>setTimeout(r,4000))
 const home=await ev(`(document.querySelector('main')||{}).innerText||''`)
 console.log('① 首页内容片段:', String(home).slice(0,60).replace(/\n/g,' | '))
 const clicked=await ev(`(()=>{const b=[...document.querySelectorAll('.lbv-nav-item')].find(x=>x.innerText.includes('插件'));
   if(!b)return 'NF'; b.click(); return 'OK'})()`)
 await new Promise(r=>setTimeout(r,1200))
 const after=await ev(`(document.querySelector('main')||{}).innerText||''`)
 console.log('② 点「插件」:',clicked)
 console.log('③ 点后内容片段:', String(after).slice(0,60).replace(/\n/g,' | '))
 console.log('④ 是否与首页相同:', String(home)===String(after) ? '❌ 完全相同（没有插件页）' : '✅ 有独立内容')
 console.log('⑤ 插件相关元素:', await ev(`document.querySelectorAll('[class*=plugin]').length`))
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,140):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
