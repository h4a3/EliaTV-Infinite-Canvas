const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9261
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
const shot=async(send,name)=>{const s=await send('Page.captureScreenshot',{format:'png'});
  if(s?.data){require('fs').writeFileSync(`E:/EliaTV-Infinite-Canvas/data/logs/wiz_${name}.png`,Buffer.from(s.data,'base64'));console.log('  截图:',name)}}
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'wz')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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

 const cv=await req('POST','/api/canvases',{name:'__wz',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'s1',type:'script',position:{x:420,y:220},data:{title:'',content:'',width:320,height:320,meta:{}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 // 选中 + 点自己编写
 const st=await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('script'));
   const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+70),y:Math.round(r.top-14)})})()`)
 {const{x,y}=JSON.parse(st); await click(x,y); await sleep(1200)}
 console.log('① 点自己编写:', await ev(`(()=>{const b=[...document.querySelectorAll('.try-item')].find(x=>x.innerText.includes('自己编写分镜脚本'));if(!b)return 'NF';b.click();return 'OK'})()`))
 await sleep(1200)
 console.log('   向导打开:', await ev(`!!document.querySelector('.sbw-panel')`), '| 全屏:', await ev(`(()=>{const p=document.querySelector('.sbw-mask');if(!p)return 'NF';const r=p.getBoundingClientRect();return Math.round(r.width)+'×'+Math.round(r.height)+' / 视口 '+window.innerWidth+'×'+window.innerHeight})()`))
 console.log('   表头:', await ev(`(()=>{const th=[...document.querySelectorAll('.sbw-table th')].map(x=>x.innerText);return th.join(' | ')})()`))
 await shot(send,'1')
 // 下一步 → 资产
 console.log('② 下一步:', await ev(`(()=>{const b=[...document.querySelectorAll('.sbw-primary')].find(x=>x.innerText.includes('准备资产'));if(!b)return 'NF';b.click();return 'OK'})()`))
 await sleep(900)
 console.log('   资产分组:', await ev(`[...document.querySelectorAll('.sbw-asset-title')].map(x=>x.innerText).join(' / ')`))
 await shot(send,'2')
 // 下一步 → 合成
 console.log('③ 下一步:', await ev(`(()=>{const b=[...document.querySelectorAll('.sbw-primary')].find(x=>x.innerText.includes('合成提示词'));if(!b)return 'NF';b.click();return 'OK'})()`))
 await sleep(900)
 console.log('   行内按钮:', await ev(`[...document.querySelectorAll('.sbw-gen1')].map(x=>x.innerText).join(' / ')`))
 await shot(send,'3')
 // 一键合成 → 浮层
 console.log('④ 一键合成:', await ev(`(()=>{const b=[...document.querySelectorAll('.sbw-primary')].find(x=>x.innerText.includes('一键合成'));if(!b)return 'NF';b.click();return 'OK'})()`))
 await sleep(900)
 console.log('   浮层:', await ev(`!!document.querySelector('.sbw-modal')`), '| 标题:', await ev(`(()=>{const m=document.querySelector('.sbw-modal-head');return m?m.innerText.split('\\n')[0]:'NF'})()`))
 await shot(send,'4')
 await req('DELETE',`/api/canvases/${cv.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
