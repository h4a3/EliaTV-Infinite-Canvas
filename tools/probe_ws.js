const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9267
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'ws')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 // 造数据：工作区A 有两张画布，工作区B 一张
 const a1=await req('POST','/api/canvases',{name:'画布 1',ratio:'16:9',workspace:'工作区A',in_workspace:true})
 const a2=await req('POST','/api/canvases',{name:'画布 2',ratio:'16:9',workspace:'工作区A',in_workspace:true})
 const b1=await req('POST','/api/canvases',{name:'画布 9',ratio:'16:9',workspace:'工作区B',in_workspace:true})
 const old=await req('POST','/api/canvases',{name:'画布 2026/10/25',ratio:'16:9'})   // 旧画布：ws_flag=0
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${a1.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await ev(`(()=>{document.documentElement.dataset.theme='oii';return 'ok'})()`)
 await sleep(700)
 console.log('⓪ 网页 title:', JSON.stringify(await ev(`document.title`)))
 console.log('   功能2显示:', JSON.stringify(await ev(`[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-name')][0].innerText`)))
 console.log('   功能3显示:', JSON.stringify(await ev(`[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-name')][1].innerText`)))
 console.log('① 胶囊段内容:', await ev(`[...document.querySelectorAll('.tl-cap')[0].children].map(c=>c.innerText.replace(/\\n/g,'')).join(' | ')`))
 console.log('   胶囊数:', await ev(`document.querySelectorAll('.tl-cap').length`), '(应 2：主胶囊 + 图标组)')
 // 场景2：当前画布在**默认工作区**（workspace=''）→ 旧画布绝不能出现
 const d0=await req('POST','/api/canvases',{name:'画布 5',ratio:'16:9'})      // 旧画布 ws_flag=0
 const d1=await req('POST','/api/canvases',{name:'画布 6',ratio:'16:9',in_workspace:true}) // 新画布 ws_flag=1
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${d0.id}?t=${Date.now()}`})
 await sleep(4200)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await sleep(600)
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(800)
 console.log('②b 默认工作区列表(不应含「画布 5」旧画布):', await ev(`[...document.querySelectorAll('.tl-cv-item')].map(x=>x.innerText.replace(/\\n/g,'')).join(' / ')||'空'`))
 console.log('   下拉左缘 vs ③左缘:', await ev(`(()=>{const m=document.querySelector('.tl-menu-under');const seg=document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-name')[1];
   if(!m||!seg)return 'NF(m='+!!m+' seg='+!!seg+')';return Math.round(m.getBoundingClientRect().left)+' vs '+Math.round(seg.getBoundingClientRect().left)})()`))
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(500)
 await req('DELETE',`/api/canvases/${d0.id}`); await req('DELETE',`/api/canvases/${d1.id}`)
 // 回到工作区A 场景
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${a1.id}?t=${Date.now()}`})
 await sleep(4200)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await sleep(600)
 // ③ 展开
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(800)
 console.log('② 画布列表(应只有工作区A的两张,不含旧画布):', await ev(`[...document.querySelectorAll('.tl-cv-item')].map(x=>x.innerText.replace(/\\n/g,'')).join(' / ')||'空'`))
 console.log('   下拉左缘 vs ③左缘:', await ev(`(()=>{const m=document.querySelector('.tl-menu-under');const seg=document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-name')[1];
   if(!m||!seg)return 'NF';return Math.round(m.getBoundingClientRect().left)+' vs '+Math.round(seg.getBoundingClientRect().left)})()`))
 // 再点一次 → 应收起
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(700)
 console.log('③ 再点箭头 → 菜单收起:', await ev(`!document.querySelector('.tl-menu')`))
 // ③ 的「＋」→ 工作区A 已有 画布1/画布2，应得「画布 3」
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(700)
 await ev(`(()=>{const b=document.querySelector('.tl-menu-add');b.click();return 'OK'})()`)
 await sleep(2600)
 console.log('   ③的＋ 新建的名字:', JSON.stringify(await ev(`(document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-name')[1].innerText||'')+''`)))
 // 回工作区A 的第一张
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${a1.id}?t=${Date.now()}`})
 await sleep(4000)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await sleep(600)
 // ① 创建新项目 → 新工作区第一张 = 画布 1
 await ev(`(()=>{const b=document.querySelector('.tl-trigger');b.click();return 'OK'})()`)
 await sleep(700)
 await ev(`(()=>{const bs=[...document.querySelectorAll('.tl-menu>button')];const b=bs.find(x=>x.innerText.includes('创建新项目'));if(b)b.click();return 'OK'})()`)
 await sleep(2800)
 console.log('   ①创建新项目 → 画布名:', JSON.stringify(await ev(`(document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-name')[1].innerText||'')+''`)))
 // ② 改名工作区
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-name')][0];b.click();return 'OK'})()`)
 await sleep(500)
 console.log('④ ②输入框出现:', await ev(`!!document.querySelector('.tl-name-input')`), '| 初值:', JSON.stringify(await ev(`(document.querySelector('.tl-name-input')||{}).value||''`)))
 await ev(`(()=>{const i=document.querySelector('.tl-name-input');const s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
   s.call(i,'工作区X');i.dispatchEvent(new Event('input',{bubbles:true}));return 'OK'})()`)
 await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,nativeVirtualKeyCode:13})
 await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,nativeVirtualKeyCode:13})
 await sleep(1200)
 console.log('⑤ 改名后 ②显示:', JSON.stringify(await ev(`[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-name')][0].innerText`)))
 const chk=await req('GET',`/api/canvases/${a1.id}`)
 const lst=await req('GET','/api/canvases')
 console.log('   后端 workspace:', JSON.stringify((lst.canvases.find(c=>c.id===a1.id)||{}).workspace))
 // ③ 列表此时应只剩工作区X 的
 await ev(`(()=>{const b=[...document.querySelectorAll('.tl-cap')[0].querySelectorAll('.tl-trigger')][1];b.click();return 'OK'})()`)
 await sleep(800)
 console.log('⑥ 改名后画布列表:', await ev(`[...document.querySelectorAll('.tl-cv-item')].map(x=>x.innerText.replace(/\\n/g,'')).join(' / ')||'空'`))
 const shot=await send('Page.captureScreenshot',{format:'png',clip:{x:0,y:0,width:460,height:280,scale:2}})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/tl_ws.png',Buffer.from(shot.data,'base64'));console.log('截图 OK')}
 for(const c of [a1,a2,b1,old]) await req('DELETE',`/api/canvases/${c.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
