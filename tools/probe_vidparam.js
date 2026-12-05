// 验证视频节点参数面板：点摘要胶囊 → 五组面板出现 → 切比例/清晰度/数量生效
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9233
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'vp-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const cv=await post('/api/canvases',{name:'__vp',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4500))
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='视频生成'&&!x.disabled);if(b){b.click();return 'OK'}return 'NF'})()`)
 await new Promise(r=>setTimeout(r,1400))
 // 关掉可能遮挡的 AI 对话浮窗
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b){b.click();return 'closed'}return 'no-float'})()`)
 await new Promise(r=>setTimeout(r,700))
 console.log('节点数:',await ev(`document.querySelectorAll('.react-flow__node').length`))
 // 用 CDP 真实点击选中节点（composer 需要 selected 才显示）
 const nb=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;
   const r=n.getBoundingClientRect();return JSON.stringify({x:r.left+r.width/2,y:r.top+r.height/2})})()`)
 if(nb){const {x,y}=JSON.parse(nb)
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})
   await new Promise(r=>setTimeout(r,1200))}
 console.log('   选中后胶囊数:',await ev(`document.querySelectorAll('.vid-sum').length`))
 console.log('   节点类型:',await ev(`(()=>{const n=document.querySelector('.react-flow__node');
   return n?(n.className||'').slice(0,80):''})()`))
 console.log('   胶囊数:',await ev(`document.querySelectorAll('.vid-sum').length`))
 console.log('① 三个胶囊:',await ev(`(()=>{const n=document.querySelector('.react-flow__node');
  return n?[...n.querySelectorAll('.composer-pill')].map(x=>x.innerText.trim().slice(0,26)).join(' | '):'NF'})()`))
 await ev(`(()=>{const b=document.querySelector('.vid-mode-cap');if(b){b.click();return 'OK'}return 'NF'})()`)
 await new Promise(r=>setTimeout(r,700))
 console.log('② 模式菜单:',await ev(`!!document.querySelector('.vid-mode')`))
 console.log('   模式项:',await ev(`[...document.querySelectorAll('.vm-item')].map(x=>x.innerText.trim()).join(' / ')`))
 await ev(`(()=>{const b=[...document.querySelectorAll('.vm-item')].find(x=>x.innerText.includes('图生视频'));if(b){b.click();return 'OK'}return 'NF'})()`)
 await new Promise(r=>setTimeout(r,600))
 console.log('③ 选「图生视频」后胶囊:',await ev(`(document.querySelector('.vid-mode-cap')||{}).innerText`))
 await ev(`(()=>{const b=document.querySelector('.vid-model-cap');if(b){b.click();return 'OK'}return 'NF'})()`)
 await new Promise(r=>setTimeout(r,700))
 console.log('④ 模型列表:',await ev(`!!document.querySelector('.vid-mlist')`))
 console.log('   模型项:',await ev(`[...document.querySelectorAll('.vml-item')].map(x=>x.innerText.trim().replace(/\\n/g,' ')).join(' / ')`).then(x=>String(x).slice(0,220)))
 console.log('   耗时徽章:',await ev(`[...document.querySelectorAll('.vml-secs')].map(x=>x.innerText).join(' ')`))
 console.log('   钻石标:',await ev(`document.querySelectorAll('.vml-diamond').length`))
 await ev(`(()=>{const b=[...document.querySelectorAll('.vml-item')].find(x=>x.innerText.includes('Wan 3.0'));if(b){b.click();return 'OK'}return 'NF'})()`)
 await new Promise(r=>setTimeout(r,600))
 console.log('⑤ 选 Wan 3.0 后胶囊:',await ev(`(document.querySelector('.vid-model-cap')||{}).innerText`))
 await ev(`(()=>{const b=document.querySelector('.vid-sum');if(b){b.click();return 'OK'}return 'NF'})()`)
 await new Promise(r=>setTimeout(r,700))
 console.log('⑥ 参数面板仍在:',await ev(`!!document.querySelector('.vid-param')`))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_vidparam.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_vidparam.png')}
 await del(`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,140):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
