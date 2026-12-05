
const { spawn } = require('child_process')
const http = require('http'); const path = require('path'); const os = require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9303
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v3'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>=8)||list.canvases[0]
  await send('Emulation.setDeviceMetricsOverride',{width:1600,height:1000,deviceScaleFactor:1,mobile:false})
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+cv.id})
  await sleep(7000)
  console.log('画布:', cv.name, '| 节点:', await ev('document.querySelectorAll(".react-flow__node").length'))
  console.log('页面里 .composer-send 数:', await ev('document.querySelectorAll(".composer-send").length'))
  console.log('页面里 .sc-send 数:', await ev('document.querySelectorAll(".sc-send").length'))
  console.log('CSS 规则 .composer-send:', await ev(`(function(){
    for (const ss of document.styleSheets) { try { for (const r of ss.cssRules) {
      if (r.selectorText === '.composer-send') { const s=r.style; return JSON.stringify({radius:s.borderRadius, bg:s.background||s.backgroundColor, color:s.color, w:s.width}) }
    } } catch(e){} }
    return '未找到'
  })()`))
  console.log('CSS 规则 .sc-send:', await ev(`(function(){
    for (const ss of document.styleSheets) { try { for (const r of ss.cssRules) {
      if (r.selectorText === '.sc-send') { const s=r.style; return JSON.stringify({radius:s.borderRadius, bg:s.background||s.backgroundColor, color:s.color}) }
    } } catch(e){} }
    return '未找到'
  })()`))
  // 实测渲染值（若有）
  console.log('实测 .composer-send:', await ev(`(function(){var el=document.querySelector('.composer-send');if(!el)return '页面上暂无';var cs=getComputedStyle(el);return JSON.stringify({radius:cs.borderRadius,bg:cs.backgroundColor,color:cs.color})})()`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
