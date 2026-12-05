// 生成 → 只建「脚本生成器」文本节点，内容是纯文本分镜；表格不填
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9260
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'so')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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

 const cv=await req('POST','/api/canvases',{name:'__so',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[
     {id:'t1',type:'text',position:{x:60,y:220},data:{title:'剧本',content:'《雾港七号》\n【序幕】\n雨夜。林砚敲门，无人应答。门缝渗出一线暗红。',fileId:null,width:320,height:210,meta:{touched:true}}},
     {id:'s1',type:'script',position:{x:480,y:220},data:{title:'',content:'',width:320,height:320,meta:{}}}],
   edges:[{id:'e1',source:'t1',target:'s1',type:'flow'}],
   viewport:{x:0,y:0,zoom:0.9}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 const st=await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('script'));
   const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+70),y:Math.round(r.top-14)})})()`)
 {const{x,y}=JSON.parse(st); await click(x,y); await sleep(1300)}
 console.log('① 点生成:', await ev(`(()=>{const b=document.querySelector('.sc-send');if(!b)return 'NF';b.click();return 'OK'})()`))
 let ok=false
 for(let i=0;i<45;i++){
   await sleep(2000)
   const gg=await req('GET',`/api/canvases/${cv.id}/graph`)
   const out=(gg.nodes||[]).find(n=>n.type==='text' && n.data?.title==='脚本生成器')
   if(out && String(out.data?.content||'').length>20){ ok=true
     console.log('② 输出节点标题:', JSON.stringify(out.data.title))
     console.log('   内容长度:', String(out.data.content).length)
     console.log('   前 80 字:', JSON.stringify(String(out.data.content).slice(0,80)))
     const sn=(gg.nodes||[]).find(n=>n.id==='s1')
     console.log('③ 表格行数:', ((sn?.data?.meta?.scriptRows)||[]).length, '(应为 0)')
     break }
 }
 if(!ok) console.log('② ❌ 未生成输出节点')
 console.log('④ 节点总数:', await ev(`document.querySelectorAll('.react-flow__node').length`))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_storyout.png',Buffer.from(shot.data,'base64'));console.log('截图 OK')}
 await req('DELETE',`/api/canvases/${cv.id}`)
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
