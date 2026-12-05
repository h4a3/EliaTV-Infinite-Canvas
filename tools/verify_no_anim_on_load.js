
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9351
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v51'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}
  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>=3)||list.canvases[0]
  await send('Emulation.setDeviceMetricsOverride',{width:1500,height:950,deviceScaleFactor:1,mobile:false})
  console.log('打开已有画布:', cv.name, '（节点', cv.node_count, '个）')
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+cv.id})
  await sleep(6000)
  console.log(await ev(`(function(){
    var out=[];
    document.querySelectorAll('.react-flow__node > .canvas-node').forEach(function(c,i){
      var tp=(c.parentElement.className.match(/react-flow__node-(\\w+)/)||[])[1]||'?';
      if(i<6) out.push(tp+' animation='+getComputedStyle(c).animationName+' 有node-enter='+c.classList.contains('node-enter'));
    });
    return out.join('\\n');
  })()`))
  // 等 3 秒再看一次，确认没有任何东西在动
  await sleep(3000)
  console.log('--- 3 秒后复查 ---')
  console.log('正在跑的动画:', await ev(`JSON.stringify(document.getAnimations().map(function(a){return a.animationName||'css'}))`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
