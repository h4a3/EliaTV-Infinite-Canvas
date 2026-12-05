// 用「自动拼接」走完：确认合成 → 应生成「脚本生成器」文本节点
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9262
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'wd')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const click=async(x,y)=>{
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})}

 const cv=await req('POST','/api/canvases',{name:'__wd',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'s1',type:'script',position:{x:420,y:220},data:{title:'',content:'',width:320,height:320,meta:{}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 const st=await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('script'));
   const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+70),y:Math.round(r.top-14)})})()`)
 {const{x,y}=JSON.parse(st); await click(x,y); await sleep(1200)}
 await ev(`(()=>{const b=[...document.querySelectorAll('.try-item')].find(x=>x.innerText.includes('自己编写分镜脚本'));b.click();return 'OK'})()`)
 await sleep(1000)
 // 填画面描述
 await ev(`(()=>{const i=[...document.querySelectorAll('.sbw-table tbody input')][1];if(!i)return 'NF';
   const s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
   s.call(i,'雨夜码头，林砚敲门，门缝渗出暗红');i.dispatchEvent(new Event('input',{bubbles:true}));return 'OK'})()`)
 await sleep(400)
 await ev(`(()=>{const b=[...document.querySelectorAll('.sbw-primary')].find(x=>x.innerText.includes('准备资产'));b.click();return 'OK'})()`)
 await sleep(700)
 await ev(`(()=>{const b=[...document.querySelectorAll('.sbw-primary')].find(x=>x.innerText.includes('合成提示词'));b.click();return 'OK'})()`)
 await sleep(700)
 await ev(`(()=>{const b=[...document.querySelectorAll('.sbw-primary')].find(x=>x.innerText.includes('一键合成'));b.click();return 'OK'})()`)
 await sleep(700)
 // 切「自动拼接」
 await ev(`(()=>{const b=[...document.querySelectorAll('.sbw-modes button')].find(x=>x.innerText.includes('自动拼接'));b.click();return 'OK'})()`)
 await sleep(300)
 await ev(`(()=>{const b=[...document.querySelectorAll('.sbw-primary')].find(x=>x.innerText.includes('确认合成'));b.click();return 'OK'})()`)
 await sleep(2500)
 const gg=await req('GET',`/api/canvases/${cv.id}/graph`)
 const out=(gg.nodes||[]).find(n=>n.type==='text' && n.data?.title==='脚本生成器')
 console.log('① 向导已关闭:', await ev(`!document.querySelector('.sbw-panel')`))
 console.log('② 输出节点:', out?JSON.stringify({标题:out.data.title, 内容:String(out.data.content||'').slice(0,60)}):'❌ 没生成')
 console.log('③ 节点总数:', (gg.nodes||[]).length)
 await req('DELETE',`/api/canvases/${cv.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
