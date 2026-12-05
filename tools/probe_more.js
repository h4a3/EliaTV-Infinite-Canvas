const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9269
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'mo')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 // 造一个带节点的工作区画布
 const a1=await req('POST','/api/canvases',{name:'画布 1',ratio:'16:9',workspace:'我的项目',in_workspace:true})
 await req('PUT',`/api/canvases/${a1.id}/graph`,{nodes:[{id:'x1',type:'text',position:{x:10,y:10},data:{content:'测试'}}],edges:[],viewport:{x:0,y:0,zoom:1}})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${a1.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await sleep(600)
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(800)
 console.log('① 列表项:', await ev(`[...document.querySelectorAll('.tl-cv-item')].map(x=>x.innerText.replace(/\\n/g,'')).join(' / ')||'空'`))
 console.log('   ⋯ 按钮数:', await ev(`document.querySelectorAll('.tl-cv-more').length`), '| ✓ 数:', await ev(`document.querySelectorAll('.tl-cv-check').length`))
 // 点 ⋯
 await ev(`(()=>{const b=document.querySelector('.tl-cv-more');b.click();return 'OK'})()`)
 await sleep(600)
 console.log('② 操作菜单:', await ev(`[...document.querySelectorAll('.tl-cv-menu button')].map(x=>x.innerText).join(' / ')||'NF'`))
 const shot=await send('Page.captureScreenshot',{format:'png',clip:{x:0,y:0,width:460,height:300,scale:2}})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_more.png',Buffer.from(shot.data,'base64'))}
 // 位置检查：菜单左缘应 > 列表右缘（不重叠）
 console.log('   菜单左缘 vs 列表右缘:', await ev(`(()=>{const m=document.querySelector('.tl-cv-menu');const l=document.querySelector('.tl-menu-under');
   if(!m||!l)return 'NF';return Math.round(m.getBoundingClientRect().left)+' vs '+Math.round(l.getBoundingClientRect().right)})()`))
 // 点空白画布 → 应关闭
 await ev(`(()=>{const c=document.querySelector('.react-flow__pane');if(c){const r=c.getBoundingClientRect();
   const x=r.left+r.width/2,y=r.top+r.height/2;
   const ev2=(t)=>new MouseEvent(t,{bubbles:true,clientX:x,clientY:y});
   c.dispatchEvent(ev2('mousedown'));c.dispatchEvent(ev2('mouseup'));c.dispatchEvent(ev2('click'));}return 'OK'})()`)
 await sleep(700)
 console.log('③ 点空白后菜单关闭:', await ev(`!document.querySelector('.tl-cv-menu')`))
 // 复制画布
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cv-menu button')].find(x=>x.innerText.includes('复制画布'));b.click();return 'OK'})()`)
 await sleep(2500)
 const lst=await req('GET','/api/canvases')
 const copies=lst.canvases.filter(c=>c.name.includes('副本'))
 console.log('③ 复制后:', copies.map(c=>c.name).join(' / ')||'❌ 没复制')
 if(copies[0]){
   const g2=await req('GET',`/api/canvases/${copies[0].id}/graph`)
   console.log('   副本里的节点数:', (g2.nodes||[]).length, '| 节点内容:', JSON.stringify((g2.nodes||[])[0]?.data?.content||''))
   await req('DELETE',`/api/canvases/${copies[0].id}`)
 }
 // ③ 的 ＋ → 工作区内下一张
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(700)
 await ev(`(()=>{const b=document.querySelector('.tl-menu-add');b.click();return 'OK'})()`)
 await sleep(2600)
 console.log('④ ③的＋ 新建的名字:', JSON.stringify(await ev(`(document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-name')[1].innerText||'')+''`)))
 console.log('   功能2(项目名):', JSON.stringify(await ev(`(document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-name')[0].innerText||'')+''`)))
 await req('DELETE',`/api/canvases/${a1.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
