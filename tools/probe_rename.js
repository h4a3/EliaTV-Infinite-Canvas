const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9265
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'rn2')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const cv=await req('POST','/api/canvases',{name:'画布 2026/10/25',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await ev(`(()=>{document.documentElement.dataset.theme='oii';return 'ok'})()`)
 await sleep(500)
 console.log('① 胶囊组数:', await ev(`document.querySelectorAll('.tl-cap').length`), '(应为 2：主胶囊 + 图标组)')
 console.log('   名字文案:', await ev(`(document.querySelector('.tl-name')||{}).innerText||'NF'`))
 // 单击名字 → 改名
 await ev(`(()=>{const b=document.querySelector('.tl-name');b.click();return 'OK'})()`)
 await sleep(500)
 console.log('② 出现输入框:', await ev(`!!document.querySelector('.tl-name-input')`), '| 已聚焦:', await ev(`document.activeElement.className.includes('tl-name-input')`))
 await ev(`(()=>{const i=document.querySelector('.tl-name-input');const s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
   s.call(i,'1213 改名测试');i.dispatchEvent(new Event('input',{bubbles:true}));return 'OK'})()`)
 await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,nativeVirtualKeyCode:13})
 await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,nativeVirtualKeyCode:13})
 await sleep(1200)
 console.log('③ 改名后显示:', await ev(`(document.querySelector('.tl-name')||{}).innerText||'(还在输入框)'`))
 const back=await req('GET',`/api/canvases/${cv.id}`)
 console.log('   后端 name:', JSON.stringify(back.name))
 // 开合并菜单
 await ev(`(()=>{const b=document.querySelector('.tl-trigger');b.click();return 'OK'})()`)
 await sleep(700)
 console.log('④ 展开态胶囊底色:', await ev(`(()=>{const c=document.querySelector('.tl-cap');const cs=getComputedStyle(c);return cs.backgroundColor+' / 文字 '+cs.color})()`))
 console.log('   合并菜单:', await ev(`(()=>{const m=document.querySelector('.tl-menu');if(!m)return 'NF';
   return JSON.stringify({头:(m.querySelector('.tl-menu-head')||{}).innerText,画布数:m.querySelectorAll('.tl-cv-item').length,
     当前勾:document.querySelectorAll('.tl-cv-item.is-on').length,
     其余:[...m.querySelectorAll('.tl-menu>button')].map(x=>x.innerText)})})()`))
 // 点 + 新建 → 默认名应为「画布 N」
 const nm=await ev(`(()=>{const b=document.querySelector('.tl-menu-add');if(!b)return 'NF';b.click();return 'OK'})()`)
 await sleep(2500)
 const nm2=await ev(`(document.querySelector('.tl-name')||{}).innerText||'NF'`)
 console.log('⑤ 点＋新建 → 新画布名:', JSON.stringify(nm2))
 const lst=await req('GET','http://127.0.0.1:8100/api/canvases')
 const mine=(lst.canvases||[]).filter(c=>String(c.name).match(/^画布 \d+$/)).map(c=>c.name)
 console.log('   当前「画布 N」系列:', mine.join(' / ')||'(无)')
 const s1=await send('Page.captureScreenshot',{format:'png',clip:{x:0,y:0,width:560,height:420,scale:2}})
 if(s1?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/tl_merged.png',Buffer.from(s1.data,'base64'));console.log('截图 OK')}
 await req('DELETE',`/api/canvases/${cv.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
