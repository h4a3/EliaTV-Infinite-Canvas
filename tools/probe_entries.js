// 验收三个入口：① 插件→设置Skill页 ② EliaTV画布→新建画布 ③ Agent→Agent页面
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9245
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'en-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const nav=async()=>{await send('Page.navigate',{url:'http://127.0.0.1:8100/'}); await new Promise(r=>setTimeout(r,3800))}

 // ── ① 插件 ──
 await nav()
 const p1=await ev(`(()=>{const b=[...document.querySelectorAll('.lbv-nav-item')].find(x=>x.innerText.includes('插件'));
   if(!b)return 'NF'; b.click(); return 'OK'})()`)
 await new Promise(r=>setTimeout(r,1400))
 console.log('① 插件:',p1,'→ 设置打开:',await ev(`!!document.querySelector('[class*=fixed][class*=inset]')`),
   '| 当前页签:',await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='Skill');
     return b?b.className.includes('c-hover')?'Skill ✅':'找到了但未高亮':'未找到'})()`))
 console.log('   内容含Skill列表:',await ev(`document.body.innerText.includes('Skill')`))
 // 关掉设置
 await ev(`(()=>{const b=document.querySelector('button[title="关闭"],button .lucide-x');return 'x'})()`)
 await ev(`(()=>{const xs=[...document.querySelectorAll('button')].filter(b=>b.querySelector('.lucide-x'));
   if(xs.length){xs[0].click();return 'closed'}return 'none'})()`)
 await new Promise(r=>setTimeout(r,800))

 // ── ② EliaTV 画布 → 新建 ──
 await nav()
 const before=await ev(`location.hash`)
 const p2=await ev(`(()=>{const b=[...document.querySelectorAll('.lbv-side-item')].find(x=>x.innerText.includes('EliaTV 画布'));
   if(!b)return 'NF'; b.click(); return 'OK'})()`)
 await new Promise(r=>setTimeout(r,2600))
 const after=await ev(`location.hash`)
 console.log('② EliaTV 画布:',p2,'| hash:',JSON.stringify(before),'→',JSON.stringify(after),
   after && after.includes('/c/') ? '✅ 进入新画布' : '❌ 未跳转')

 // ── ③ Agent 页 ──
 await nav()
 const p3=await ev(`(()=>{const b=[...document.querySelectorAll('.lbv-side-item')].find(x=>x.innerText.includes('Agent'));
   if(!b)return 'NF'; b.click(); return 'OK'})()`)
 await new Promise(r=>setTimeout(r,1200))
 console.log('③ Agent:',p3,'→ 页面渲染:',await ev(`!!document.querySelector('.ag-root')`))
 console.log('   结构:',await ev(`(()=>{const r=document.querySelector('.ag-root');if(!r)return 'NF';
   return JSON.stringify({标题:(r.querySelector('.ag-title')||{}).innerText||'',
     输入卡:!!r.querySelector('.ag-input-card'),
     工具条残留:r.querySelectorAll('.ag-top-item,.ag-promo,.ag-points,.ag-avatar').length,
     分类:r.querySelectorAll('.ag-chip').length, 卡片:r.querySelectorAll('.ag-card').length,
     卡片标题:[...r.querySelectorAll('.ag-card-title')].map(x=>x.innerText).join('/')})})()`))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_agent.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_agent.png')}
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,180):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
