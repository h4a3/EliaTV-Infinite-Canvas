
const { spawn } = require('child_process')
const http=require('http'); const path=require('path'); const os=require('os')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9343
const getJSON=(p)=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const proc=spawn(CHROME,['--headless=new','--remote-debugging-port='+PORT,'--user-data-dir='+path.join(os.tmpdir(),'v43'),'--no-first-run','--disable-gpu','--window-size=1500,950','about:blank'],{stdio:'ignore'})
  for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
  const WS=require('ws'); const t=(await getJSON('/json/list')).find(x=>x.type==='page')
  const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async(e)=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?'ERR:'+a.exceptionDetails.text:undefined)}

  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>=2)||list.canvases[0]
  await send('Emulation.setDeviceMetricsOverride',{width:1500,height:950,deviceScaleFactor:1,mobile:false})
  await send('Page.navigate',{url:'http://127.0.0.1:8100/#/c/'+cv.id})
  await sleep(6000)

  // ★ 决定性验证：动态插入一个「和真实节点同结构」的元素，在不同时刻采样 clip-path
  console.log('注入测试节点并采样 clip-path / transform / opacity：')
  console.log(await ev(`new Promise(function(res){
    var host=document.createElement('div');
    host.className='react-flow__node react-flow__node-text';
    host.style.cssText='position:fixed;left:200px;top:200px;width:240px;height:120px;z-index:9999';
    host.innerHTML='<div class="canvas-node" style="width:100%;height:100%;background:#333;color:#fff">动画采样</div>';
    document.body.appendChild(host);
    var el=host.firstChild;
    var out=[];
    function snap(tag){
      var cs=getComputedStyle(el);
      out.push(tag+' clip='+cs.clipPath+' op='+Number(cs.opacity).toFixed(2)+' tf='+cs.transform.replace('matrix(','').slice(0,26));
    }
    snap('t=0ms  ');
    setTimeout(function(){snap('t=80ms ')},80);
    setTimeout(function(){snap('t=180ms')},180);
    setTimeout(function(){snap('t=340ms')},340);
    setTimeout(function(){snap('t=600ms'); host.remove(); res(out.join('\\n'))},600);
  })`))
  ws.close(); proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
