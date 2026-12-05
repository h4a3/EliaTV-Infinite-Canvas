// ① 对话框不再被灌入剧本 ② 缩略图在对话框里 ③ 连上游后卡片只有居中图标
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9259
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'fn')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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

 const cv=await req('POST','/api/canvases',{name:'__fn',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[
     {id:'t1',type:'text',position:{x:80,y:200},data:{title:'剧本',content:'《雾港七号》\n雨夜，码头仓库外。',fileId:null,width:320,height:210,meta:{touched:true}}},
     {id:'s1',type:'script',position:{x:520,y:200},data:{title:'',content:'',width:320,height:320,meta:{}}}],
   edges:[{id:'e1',source:'t1',target:'s1',type:'flow'}],
   viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 console.log('① 卡片里有缩略图吗:', await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('script'));
   return n?!!n.querySelector('.sc-upstream'):'NF'})()`), '(应为 false)')
 console.log('   连上游后「尝试」列表:', await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('script'));
   return n?(n.innerText.includes('尝试:')?'还在 ❌':'已隐藏 ✅'):'NF'})()`))
 // 选中脚本节点
 const st=await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('script'));
   const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+70),y:Math.round(r.top-14)})})()`)
 {const{x,y}=JSON.parse(st); await click(x,y); await sleep(1300)}
 console.log('② 对话框里的缩略图:', await ev(`document.querySelectorAll('.sc-composer .sc-upstream .tn-ref-thumb').length`), '(应为 1)')
 console.log('   对话框内容长度:', await ev(`(()=>{const t=document.querySelector('.sc-ta');return t?t.value.length:'NF'})()`), '(应为 0)')
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_final.png',Buffer.from(shot.data,'base64'));console.log('截图 OK')}
 await req('DELETE',`/api/canvases/${cv.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
