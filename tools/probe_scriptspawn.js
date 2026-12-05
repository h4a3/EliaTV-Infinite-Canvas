// 点「生成分镜」→ 是否自动建「脚本生成器」文本节点 + 连线 + 内容
const { spawn } = require('child_process'); const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9252
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
function req(method,p,body){return new Promise(res=>{const d=body?JSON.stringify(body):null
  const rq=http.request({host:'127.0.0.1',port:8100,path:p,method,headers:d?{'Content-Type':'application/json','Content-Length':Buffer.byteLength(d)}:{}},
    r=>{let b='';r.on('data',x=>b+=x);r.on('end',()=>{try{res(JSON.parse(b))}catch{res({})}})})
  rq.on('error',()=>res({})); if(d)rq.write(d); rq.end()})}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
const SCRIPT = [
'《雾港七号》',
'**类型**：悬疑 / 犯罪 / 短剧',
'**时长建议**：60–90秒',
'**基调**：冷峻 × 潮湿雨夜 × 反转',
'【序幕】',
'【雾港 · 码头仓库 · 夜】',
'雨。铁皮屋顶被打得噼啪作响。',
'林砚（男，32岁）拎着工具箱站在卷帘门外。',
'门缝里透出一线黄光，忽明忽暗。',
'他抬手敲门。无人应答。',
'低头——门缝渗出一线暗红。',
'他的呼吸停了一拍。',
'【第一幕】',
'【仓库内部 · 夜】',
'林砚掀帘而入。',
'灯下一把空椅，绳索垂地，人不见了。',
'他蹲下，指尖沾到尚未干透的血。',
'身后传来金属摩擦声。',
'他猛然回头，只见自己的影子投在铁皮墙上。',
'影子比他的动作慢了半秒。',
].join('\n')

;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'ss-probe')}`,'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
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

 const cv=await req('POST','/api/canvases',{name:'__ss',ratio:'16:9'})
 const g=await req('GET',`/api/canvases/${cv.id}/graph`)
 await req('PUT',`/api/canvases/${cv.id}/graph`,{
   nodes:[{id:'s1',type:'script',position:{x:260,y:240},
     data:{title:'',content:'',width:320,height:320,meta:{genScriptPrompt: SCRIPT}}}],
   edges:[], viewport:{x:0,y:0,zoom:1}, baseRevision:g.revision??null})
 await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}?t=${Date.now()}`})
 await sleep(4400)
 await ev(`(()=>{const b=document.querySelector('button[title="关闭 AI 对话"]');if(b)b.click();return 'ok'})()`)
 // 选中
 const tb=await ev(`(()=>{const e=document.querySelector('.node-title-text')||document.querySelector('.node-title');if(!e)return null;
   const r=e.getBoundingClientRect();return JSON.stringify({x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)})})()`)
 const p1=JSON.parse(tb); await click(p1.x,p1.y); await sleep(1200)
 console.log('① 节点数(前):', await ev(`document.querySelectorAll('.react-flow__node').length`))
 console.log('   提示词已填:', await ev(`(()=>{const t=document.querySelector('.sc-ta');return t?t.value.length:0})()`))
 // 选一个 Skill 再生成
 const sk=await ev(`(()=>{const b=document.querySelector('.sc-skill');if(b)b.click();return 'OK'})()`)
 await sleep(1200)
 const pick=await ev(`(()=>{const it=[...document.querySelectorAll('.sk-item')];if(!it.length)return 'NF';it[0].click();return it[0].innerText.split('\\n')[0]})()`)
 await sleep(800)
 console.log('   选中Skill:', pick, '| 胶囊:', await ev(`(document.querySelector('.sc-skill')||{}).innerText`))
 // 点发送（让模型拆）
 console.log('② 点生成:', await ev(`(()=>{const b=document.querySelector('.sc-send');if(!b)return 'NF';b.click();return 'OK'})()`))
 // 等生成（最多 60s）
 let done=false
 for(let i=0;i<40;i++){
   await sleep(1500)
   const n=await ev(`document.querySelectorAll('.react-flow__node').length`)
   const err=await ev(`(()=>{const e=document.querySelector('.composer-err,.text-\\\\[var\\\\(--c-danger\\\\)\\\\]');return e?e.innerText:''})()`)
   if(n>=2){done=true;break}
   if(err){console.log('   错误提示:', String(err).slice(0,120));break}
 }
 console.log('③ 节点数(后):', await ev(`document.querySelectorAll('.react-flow__node').length`), done?'✅ 已新建':'（可能生成失败/超时）')
 console.log('   新节点信息:', await ev(`(()=>{const ns=[...document.querySelectorAll('.react-flow__node')];
   const t=ns.find(n=>n.className.includes('node-text'));
   if(!t)return '无文本节点';
   return JSON.stringify({标题:(t.querySelector('.node-title-text')||{}).innerText||'',
     正文长度:(t.querySelector('.node-body')||{}).innerText?.length||0,
     正文开头:((t.querySelector('.node-body')||{}).innerText||'').slice(0,40)})})()`))
 console.log('   连线数:', await ev(`document.querySelectorAll('.react-flow__edge').length`))
 await sleep(2500)
 const saved=await req('GET',`/api/canvases/${cv.id}/graph`)
 const sn=(saved.nodes||[]).find(n=>n.type==='script')
 const rws=sn?.data?.meta?.scriptRows||[]
 console.log('   分镜行数:', rws.length)
 rws.slice(0,3).forEach((r,i)=>console.log(`   镜头${i+1}:", 时长=${JSON.stringify(r.duration)} 景别=${JSON.stringify(r.shot)} 角色=${JSON.stringify(r.roles)} 运镜=${JSON.stringify((r.move||'').slice(0,26))}`))
 console.log('   描述首条:', JSON.stringify((rws[0]?.desc||'').slice(0,50)))
 const shot=await send('Page.captureScreenshot',{format:'png'})
 if(shot?.data){require('fs').writeFileSync('E:/EliaTV-Infinite-Canvas/data/logs/probe_scriptspawn.png',Buffer.from(shot.data,'base64'));console.log('截图: data/logs/probe_scriptspawn.png')}
 await req('DELETE',`/api/canvases/${cv.id}`)
 console.log(errs.length?'❌ '+String(errs[0]).slice(0,160):'✅ 无异常')
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
