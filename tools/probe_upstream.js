// 直连场景：上游文本节点已有剧本 → 脚本节点点生成 → 应读上游并拆出分镜
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9256
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
const SCRIPT='《雾港七号》\n【序幕】\n【雾港 · 码头仓库 · 夜】\n雨夜。林砚敲门，无人应答。门缝渗出一线暗红。'
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'up-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
 for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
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

 const cv=await req('POST','/api/canvases',{name:'__up',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[
     {id:'t1',type:'text',position:{x:80,y:240},data:{title:'剧本',content:SCRIPT,fileId:null,width:320,height:210,meta:{touched:true}}},
     {id:'s1',type:'script',position:{x:520,y:240},data:{title:'',content:'',width:320,height:320,meta:{}}},
   ],
   edges:[{id:'e1',source:'t1',target:'s1',type:'flow'}],
   viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 console.log('① 上游缩略图:', await ev(`document.querySelectorAll('.sc-upstream .tn-ref-thumb').length`))
 // 选中脚本节点（点标题栏左侧，避开按钮）
 const st=await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('script'));
   if(!n)return null;const r=n.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+60),y:Math.round(r.top-12)})})()`)
 if(st){const{x,y}=JSON.parse(st); await click(x,y); await sleep(1200)}
 console.log('② composer 出现:', await ev(`!!document.querySelector('.sc-composer')`))
 console.log('③ 点生成:', await ev(`(()=>{const b=document.querySelector('.sc-send');if(!b)return 'NF';b.click();return 'OK'})()`))
 // 轮询后端图
 let rows=0
 for(let i=0;i<40;i++){
   await sleep(2000)
   const gg=await req('GET',`/api/canvases/${cv.id}/graph`)
   const sn=(gg.nodes||[]).find(n=>n.id==='s1')
   rows=((sn?.data?.meta?.scriptRows)||[]).length
   if(rows>0) break
   const errTxt=await ev(`(()=>{const n=[...document.querySelectorAll('.react-flow__node')].find(x=>x.className.includes('script'));
     return n?(n.textContent||'').includes('失败')||(n.textContent||'').includes('未登录'):false})()`)
   if(errTxt){ console.log('   节点出现错误提示'); break }
 }
 console.log('④ 分镜行数:', rows, rows>0?'✅ 读取上游并拆分成功':'❌ 未拆出')
 await req('DELETE',`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,120):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
