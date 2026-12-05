const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9264
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'tl')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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
 const cv=await req('POST','/api/canvases',{name:'画布 1',ratio:'16:9'})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 await ev(`(()=>{document.documentElement.dataset.theme='oii';return 'ok'})()`)
 await sleep(700)
 console.log('① 胶囊边框:', await ev(`(()=>{const c=document.querySelector('.tl-cap');return c?getComputedStyle(c).borderTopWidth+' '+getComputedStyle(c).borderTopStyle:'NF'})()`))
 console.log('   左侧内容:', await ev(`(()=>{const c=document.querySelector('.tl-cap');return c?c.innerText.replace(/\\n/g,' '):'NF'})()`))
 console.log('   胶囊数:', await ev(`document.querySelectorAll('.tl-cap').length`))
 console.log('   右侧图标数:', await ev(`(()=>{const cs=document.querySelectorAll('.tl-cap');return cs.length>2?cs[2].querySelectorAll('button').length:'NF'})()`))
 const s1=await send('Page.captureScreenshot',{format:'png',clip:{x:0,y:0,width:560,height:70,scale:2}})
 if(s1?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/tl_closed.png',Buffer.from(s1.data,'base64'))}
 // 开画布切换器
 await ev(`(()=>{const cs=document.querySelectorAll('.tl-cap');const b=cs[1].querySelector('.tl-name');if(b)b.click();return 'OK'})()`)
 await sleep(800)
 console.log('   画布下拉头:', await ev(`(()=>{const h=document.querySelector('.tl-menu-head');return h?h.innerText.replace(/\\n/g,' '):'NF'})()`))
 console.log('   画布列表项数:', await ev(`document.querySelectorAll('.tl-cv-item').length`))
 console.log('   当前项打勾:', await ev(`document.querySelectorAll('.tl-cv-item.is-on').length`))
 console.log('   列表限高:', await ev(`(()=>{const l=document.querySelector('.tl-cv-list');return l?getComputedStyle(l).maxHeight+' scroll='+l.scrollHeight:'NF'})()`))
 const s3=await send('Page.captureScreenshot',{format:'png',clip:{x:0,y:0,width:560,height:300,scale:2}})
 if(s3?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/tl_cvmenu.png',Buffer.from(s3.data,'base64'))}
 await ev(`(()=>{const b=document.querySelector('.tl-cv-item');if(b)b.click();return 'OK'})()`)
 await sleep(600)
 // 开项目菜单
 await ev(`(()=>{const b=document.querySelector('.tl-trigger');b.click();return 'OK'})()`)
 await sleep(800)
 console.log('② 菜单项:', await ev(`[...document.querySelectorAll('.tl-menu button')].map(x=>x.innerText).join(' / ')`))
 const s2=await send('Page.captureScreenshot',{format:'png',clip:{x:0,y:0,width:560,height:340,scale:2}})
 if(s2?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/tl_menu.png',Buffer.from(s2.data,'base64'))}
 console.log('   截图: tl_closed / tl_menu')
 await req('DELETE',`/api/canvases/${cv.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
