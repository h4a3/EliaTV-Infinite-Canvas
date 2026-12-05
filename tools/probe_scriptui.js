// 验收脚本节点新 composer：结构 + 模型面板不再被裁
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9249
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'su-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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

 const cv=await req('POST','/api/canvases',{name:'__su',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'s1',type:'script',position:{x:300,y:260},data:{title:'',content:'',width:320,height:320,meta:{}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await new Promise(r=>setTimeout(r,4400))
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 // 选中（点标题栏）
 const tb=await ev(`(()=>{const e=document.querySelector('.node-title-text')||document.querySelector('.node-title');if(!e)return null;
   const r=e.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)})})()`)
 if(tb){const{x,y}=JSON.parse(tb)
   await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1})
   await send('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',clickCount:1})
   await new Promise(r=>setTimeout(r,1200))}
 console.log('① composer 渲染:', await ev(`!!document.querySelector('.sc-composer')`))
 console.log('   结构:', await ev(`(()=>{const c=document.querySelector('.sc-composer');if(!c)return 'NF';
   return JSON.stringify({参考图:!!c.querySelector('.sc-ref'),
     放大:!!c.querySelector('.sc-head .sc-ico'),
     占位:(c.querySelector('.sc-ta')||{}).placeholder,
     模型:(c.querySelector('.sc-model')||{}).innerText||'',
     发送:!!c.querySelector('.sc-send'),
     圆角:getComputedStyle(c).borderRadius, 背景:getComputedStyle(c).backgroundColor})})()`))
 const shot0=await send('Page.captureScreenshot',{format:'png'})
 if(shot0?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_scriptui_closed.png',Buffer.from(shot0.data,'base64'));console.log('截图(关闭态): data/logs/probe_scriptui_closed.png')}
 // 打开模型面板
 console.log('② 点模型:', await ev(`(()=>{const b=document.querySelector('.sc-model');if(!b)return 'NF';b.click();return 'OK'})()`))
 await new Promise(r=>setTimeout(r,800))
 console.log('   面板存在:', await ev(`!!document.querySelector('.model-panel')`))
 console.log('   裁切检查:', await ev(`(()=>{const pn=document.querySelector('.model-panel');const cp=document.querySelector('.sc-composer');
   if(!pn||!cp)return 'NF';const pr=pn.getBoundingClientRect();const cr=cp.getBoundingClientRect();
   const cx=Math.round(pr.left+pr.width/2), cy=Math.round(pr.top+pr.height/2);
   const hit=document.elementFromPoint(cx,cy);
   return JSON.stringify({面板:Math.round(pr.top)+'~'+Math.round(pr.bottom),
     composer:Math.round(cr.top)+'~'+Math.round(cr.bottom),
     面板中心命中: hit? (hit.closest('.model-panel')?'面板自身 ✅':'被遮挡:'+hit.tagName+'.'+String(hit.className).slice(0,30)) : 'null',
     composerOverflow:getComputedStyle(cp).overflow,
     项数:pn.querySelectorAll('.model-item').length})})()`))
 await new Promise(r=>setTimeout(r,300))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_scriptui.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_scriptui.png')}
 await req('DELETE',`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,160):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
