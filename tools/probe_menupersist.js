// 复现：开模型菜单 → 点空白画布 → 再选中节点 → 菜单是否还在
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9250
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'mp-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const click=async(x,y)=>{
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})}

 for(const [label,type,menuSel,panelSel] of [['脚本','script','.sc-model','.model-panel'],['文本','text','.engine-pill','.engine-menu']]){
   const cv=await req('POST','/api/canvases',{name:'__mp',ratio:'16:9'})
   const g=await req('GET',`/api/canvases/${cv.id}/graph`)
   await req('PUT',`/api/canvases/${cv.id}/graph`,{
     nodes:[{id:'n1',type,position:{x:300,y:260},data:{title:'',content:'',width:320,height:320,meta:{}}}],
     edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
   await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
   await new Promise(r=>setTimeout(r,4300))
   await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
   // 选中
   const tb=await ev(`(()=>{const e=document.querySelector('.node-title-text')||document.querySelector('.node-title');if(!e)return null;
     const r=e.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)})})()`)
   const t1=JSON.parse(tb); await click(t1.x,t1.y); await new Promise(r=>setTimeout(r,1100))
   // 开菜单
   const opened=await ev(`(()=>{const b=document.querySelector('${menuSel}');if(!b)return 'NF';b.click();return 'OK'})()`)
   await new Promise(r=>setTimeout(r,700))
   console.log(`   ${label} composer在:`, await ev(`!!document.querySelector('.node-composer')`))
   const v1=await ev(`!!document.querySelector('${panelSel}')`)
   // 点空白画布（左上角落空处）
   await click(120,500); await new Promise(r=>setTimeout(r,900))
   const v2=await ev(`!!document.querySelector('${panelSel}')`)
   // 再选中节点
   await click(t1.x,t1.y); await new Promise(r=>setTimeout(r,1100))
   const v3=await ev(`!!document.querySelector('${panelSel}')`)
   console.log(`${label}: 开菜单=${opened} → 开=${v1} → 点空白后=${v2} → 再选中=${v3} ${v3?'❌ 又弹出来了':'✅ 保持关闭'}`)
   await req('DELETE',`/api/canvases/${cv.id}`)
 }
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,140):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
