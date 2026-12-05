// 验证脚本节点：模型胶囊可点、菜单**向上**展开、能选中并回显
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9235
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function post(p,body){return new Promise(res=>{const d=JSON.stringify(body);const rq=http.request({host:'127.0.0.1',port:8100,path:p,method:'POST',headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}},r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})});rq.on('error',()=>res({}));rq.write(d);rq.end()})}
function del(p){return new Promise(res=>{http.request({host:'127.0.0.1',port:8100,path:p,method:'DELETE'},r=>{r.resume();r.on('end',res)}).on('error',res).end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'sm-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const cv=await post('/api/canvases',{name:'__sm',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4500))
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 // 用「剧本生成」空态按钮建脚本节点
 await ev(`(()=>{const b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='剧本生成'&&!x.disabled);if(b){b.click();return 'OK'}return 'NF'})()`)
 await new Promise(r=>setTimeout(r,1400))
 console.log('节点数:',await ev(`document.querySelectorAll('.react-flow__node').length`))
 // 选中（CDP 真实点击）
 const nb=await ev(`(()=>{const n=document.querySelector('.react-flow__node');if(!n)return null;const r=n.getBoundingClientRect();return JSON.stringify({x:r.left+r.width/2,y:r.top+20})})()`)
 if(nb){const{x,y}=JSON.parse(nb)
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})
   await new Promise(r=>setTimeout(r,1200))}
 console.log('① composer 出现:',await ev(`!!document.querySelector('.node-composer')`))
 console.log('   胶囊:',await ev(`(()=>{const c=document.querySelector('.node-composer .composer-foot');
   return c?[...c.children].map(x=>x.innerText.trim().slice(0,18)).join(' | '):'NF'})()`))
 console.log('② 点模型胶囊:',await ev(`(()=>{const btns=[...document.querySelectorAll('.node-composer .composer-pill')];
   const b=btns.find(x=>x.innerText.includes('DeepSeek')||x.title.includes('拆分用'));
   if(!b)return 'NF'; b.click(); return 'OK'})()`))
 await new Promise(r=>setTimeout(r,900))
 console.log('③ 菜单在DOM:',await ev(`!!document.querySelector('.model-panel')`))
 console.log('   菜单方向:',await ev(`(()=>{const p=document.querySelector('.model-panel');
   if(!p)return 'NF'; const r=p.getBoundingClientRect();
   const btn=[...document.querySelectorAll('.node-composer .composer-pill')].find(x=>x.title.includes('拆分用'));
   const br=btn?btn.getBoundingClientRect():null;
   return JSON.stringify({菜单位置:Math.round(r.top)+'~'+Math.round(r.bottom),
     胶囊位置:br?Math.round(br.top)+'~'+Math.round(br.bottom):'?',
     方向: br && r.bottom <= br.top+2 ? '向上 ✅' : '不是向上 ❌'})})()`))
 console.log('④ 菜单项数:',await ev(`document.querySelectorAll('.model-panel .model-item').length`))
 console.log('   前3项:',await ev(`[...document.querySelectorAll('.model-panel .model-item b')].slice(0,3).map(x=>x.innerText).join(' / ')`))
 console.log('⑤ 选第2项:',await ev(`(()=>{const it=document.querySelectorAll('.model-panel .model-item')[1];
   if(!it)return 'NF'; it.click(); return 'OK'})()`))
 await new Promise(r=>setTimeout(r,800))
 console.log('   胶囊回显:',await ev(`(()=>{const b=[...document.querySelectorAll('.node-composer .composer-pill')]
   .find(x=>x.title.includes('拆分用'));return b?b.innerText.trim():'NF'})()`))
 console.log('   菜单已收起:',await ev(`!document.querySelector('.model-panel')`))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_scriptmenu.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_scriptmenu.png')}
 await del(`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,150):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
