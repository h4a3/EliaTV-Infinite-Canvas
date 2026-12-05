// 空节点点「剧本生成分镜脚本」：不应报错，应唤出输入框并聚焦
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9255
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'ec-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
 for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
 const WS=require('ws');const t=(await getJSON('/json/list')).find(x=>x.type==='page')
 const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
 let id=0;const pend=new Map();const errs=[]
 const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
 await new Promise(r=>ws.on('open',r))
 ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return}
  if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id);return}
  if(m.method==='Network.requestWillBeSent' && String(m.params.request.url).includes('/api/deepseek/chat')) chatFired=true
  if(m.method==='Runtime.exceptionThrown')errs.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text)})
 await send('Runtime.enable');await send('Page.enable');await send('Network.enable')
 let chatFired=false
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}

 const cv=await req('POST','/api/canvases',{name:'__ec',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'s1',type:'script',position:{x:300,y:240},data:{title:'',content:'',width:320,height:320,meta:{}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 console.log('① 点之前 composer 在:', await ev(`!!document.querySelector('.sc-composer')`))
 console.log('② 点「剧本生成分镜脚本」:', await ev(`(()=>{const b=[...document.querySelectorAll('.try-item')].find(x=>x.innerText.includes('剧本生成分镜脚本'));
   if(!b)return 'NF'; b.click(); return 'OK'})()`))
 await sleep(900)
 console.log('③ 节点数:', await ev(`document.querySelectorAll('.react-flow__node').length`))
 console.log('   新文本节点:', await ev(`(()=>{const t=[...document.querySelectorAll('.react-flow__node')].find(n=>n.className.includes('node-text'));
   if(!t)return 'NF'; return JSON.stringify({标题:(t.querySelector('.node-title-text')||{}).innerText||'', 选中:t.className.includes('selected')})})()`))
 console.log('   连线数:', await ev(`document.querySelectorAll('.react-flow__edge').length`))
 console.log('   红色报错还在:', await ev(`document.body.innerText.includes('请先在下方输入剧本内容')`))
 console.log('   提示语:', await ev(`(()=>{const t=document.body.innerText;const i=t.indexOf('已在左侧');return i>=0?t.slice(i,i+30):'(toast 已淡出)'})()`))
 // 往新建的文本节点写内容，再点一次生成 → 应读上游文本并把分镜拆出来
 const tid=await ev(`(()=>{const t=[...document.querySelectorAll('.react-flow__node')].find(n=>n.className.includes('node-text'));
   return t?t.getAttribute('data-id'):''})()`)
 await ev(`(()=>{window.dispatchEvent(new CustomEvent('node:update',{detail:{id:'${tid}',
   patch:{content:'《雾港七号》\n雨夜，码头仓库外。林砚敲门，无人应答。门缝渗出一线暗红。', meta:{touched:true}}}}));return 'OK'})()`)
 await sleep(1200)
 console.log('   上游节点内容长度:', await ev(`(()=>{const t=[...document.querySelectorAll('.react-flow__node')].find(n=>n.className.includes('node-text'));
   return t?(t.innerText||'').replace(/\\s+/g,'').length:0})()`))
 console.log('   上游节点 DOM 文本:', JSON.stringify(await ev(`(()=>{const t=[...document.querySelectorAll('.react-flow__node')].find(n=>n.className.includes('node-text'));
   return t?(t.innerText||'').slice(0,40):''})()`)))
 // 重新选中脚本节点，让它出现 composer 与 try-item
 const st=await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('node-script'));
   if(!n)return null;const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+16)})})()`)
 if(st){const{x,y}=JSON.parse(st)
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1}); await sleep(1100)}
 const before=await ev(`document.querySelectorAll('.react-flow__node').length`)
 const clicked=await ev(`(()=>{const b=[...document.querySelectorAll('.try-item')].find(x=>x.innerText.includes('剧本生成分镜脚本'))
   || document.querySelector('.sc-send'); if(!b)return 'NF'; b.click(); return 'OK'})()`)
 let rows=0
 for(let i=0;i<30;i++){ await sleep(1500)
   const t=await ev(`document.body.innerText`); if(/个分镜/.test(t)) break }
 await sleep(1200)
 const saved=await req('GET',`/api/canvases/${cv.id}/graph`)
 const sn=(saved.nodes||[]).find(n=>n.type==='script')
 rows=(sn?.data?.meta?.scriptRows||[]).length
 console.log('   节点报错:', JSON.stringify(await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('node-script'));
   return n?n.innerText.split('\\n').filter(l=>l.length>4).slice(-3).join(' ⏎ '):''})()`)))
 console.log('   发出的chat请求:', chatFired)
 console.log('   脚本节点全文:', JSON.stringify(await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('node-script'));
   return n?(n.innerText||'').replace(/\\n+/g,' | ').slice(0,220):''})()`)))
 console.log('④ 写入上游后点生成:', clicked, '| 节点数', before, '→', await ev(`document.querySelectorAll('.react-flow__node').length`), '| 分镜行数:', rows)
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_emptyclick.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_emptyclick.png')}
 await req('DELETE',`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,140):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
