// ① 点按钮只建节点、不发 AI ② 连上后内容进对话框 ③ 改节点内容→对话框实时变 ④ ↑ 才拆分
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9258
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'sy')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
 for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
 const WS=require('ws');const t=(await getJSON('/json/list')).find(x=>x.type==='page')
 const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
 let id=0;const pend=new Map();let chat=0
 const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
 await new Promise(r=>ws.on('open',r))
 ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return}
  if(m.method==='Network.requestWillBeSent'&&String(m.params.request.url).includes('/api/deepseek/chat'))chat++
  if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
 await send('Runtime.enable');await send('Page.enable');await send('Network.enable')
 const ev=async e=>{const r=await send('Runtime.evaluate',{expression:e,returnByValue:true});return r&&r.result?r.result.value:undefined}
 const click=async(x,y)=>{
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})}

 const cv=await req('POST','/api/canvases',{name:'__sy',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'s1',type:'script',position:{x:460,y:220},data:{title:'',content:'',width:320,height:320,meta:{}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 chat=0
 console.log('① 点按钮:', await ev(`(()=>{const b=[...document.querySelectorAll('.try-item')].find(x=>x.innerText.includes('剧本生成分镜脚本'));if(!b)return 'NF';b.click();return 'OK'})()`))
 await sleep(1500)
 console.log('   节点数:', await ev(`document.querySelectorAll('.react-flow__node').length`), '| 发出AI请求:', chat, chat===0?'✅ 未调用':'❌ 调用了')
 console.log('   剧本节点正文长度:', await ev(`(()=>{const t=[...document.querySelectorAll('.react-flow__node')].find(n=>n.className.includes('node-text'));
   return t?(t.innerText||'').replace(/\\s+/g,'').length:0})()`))
 // 选中脚本节点看对话框
 const st=await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('script'));
   const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+60),y:Math.round(r.top-14)})})()`)
 {const{x,y}=JSON.parse(st); await click(x,y); await sleep(1300)}
 console.log('② 对话框内容长度:', await ev(`(()=>{const t=document.querySelector('.sc-ta');return t?t.value.length:0})()`))
 // 改节点内容 → 对话框是否实时同步
 const tid=await ev(`(()=>{const t=[...document.querySelectorAll('.react-flow__node')].find(n=>n.className.includes('node-text'));
   return t?t.getAttribute('data-id'):''})()`)
 await ev(`(()=>{window.dispatchEvent(new CustomEvent('node:update',{detail:{id:'${tid}',patch:{content:'《测试同步》第一行\\n第二行'}}}));return 'OK'})()`)
 await sleep(1000)
 console.log('③ 改节点后对话框:', JSON.stringify(await ev(`(()=>{const t=document.querySelector('.sc-ta');return t?t.value.slice(0,20):'NF'})()`)))
 // ↑ 拆分
 chat=0
 await ev(`(()=>{const b=document.querySelector('.sc-send');if(b)b.click();return 'OK'})()`)
 await sleep(1200)
 console.log('④ 点↑后 AI 请求:', chat, chat>0?'✅ 已触发拆分':'❌ 没触发')
 await req('DELETE',`/api/canvases/${cv.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
