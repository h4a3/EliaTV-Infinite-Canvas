// 生成一张 logo 确认预览（图标多尺寸 + 横版字标）
const { spawn } = require('child_process'); const fs=require('fs'); const path=require('path'); const os=require('os'); const http=require('http')
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe', PORT=9278
const getJSON=p=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:PORT,path:p},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
const OUT='E:/EliaTV-Infinite-Canvas/assets/logo'
;(async()=>{
 const proc=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,`--user-data-dir=${path.join(os.tmpdir(),'pv')}`,'--no-first-run','--disable-gpu','--window-size=1200,760','about:blank'],{stdio:'ignore'})
 for(let i=0;i<40;i++){try{await getJSON('/json/version');break}catch{await sleep(250)}}
 const WS=require('ws');const t=(await getJSON('/json/list')).find(x=>x.type==='page')
 const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
 let id=0;const pend=new Map()
 const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
 await new Promise(r=>ws.on('open',r))
 ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return}
  if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
 await send('Runtime.enable');await send('Page.enable')
 const mark=fs.readFileSync(OUT+'/elia-mark.svg','utf-8')
 const logo=fs.readFileSync(OUT+'/elia-logo.svg','utf-8')
 const sz=(n,extra='')=>`<div style="text-align:center;${extra}"><div style="width:${n}px;height:${n}px">${mark.replace('width="512" height="512"',`width="${n}" height="${n}"`)}</div><p style="color:#7d8794;font:12px system-ui;margin:8px 0 0">${n}px</p></div>`
 const page=`<!doctype html><meta charset=utf-8><body style="margin:0;background:#0b0f14;font-family:system-ui">
 <div style="padding:34px 40px">
   <div style="color:#e9eef5;font-size:19px;font-weight:600;margin-bottom:6px">EliaTV · 应用图标（手绘稿 v1）</div>
   <div style="color:#7d8794;font-size:13px;margin-bottom:26px">概念：无限画布（∞）+ 视频播放（▶ 嵌在右环）｜灰白单色（与深色画布同一套质感）</div>
   <div style="display:flex;gap:30px;align-items:flex-end">
     ${sz(160)}${sz(96)}${sz(64)}${sz(48)}${sz(32)}
     <div style="text-align:center;background:#f4f6f9;padding:14px;border-radius:14px">${sz(96)}<p style="color:#667;font:12px system-ui;margin:8px 0 0">浅底</p></div>
   </div>
   <div style="margin-top:36px;color:#e9eef5;font-size:19px;font-weight:600;margin-bottom:14px">横版字标</div>
   <div style="width:520px">${logo.replace('width="760" height="200"','width="520" height="137"')}</div>
 </div></body>`
 await send('Emulation.setDeviceMetricsOverride',{width:1200,height:760,deviceScaleFactor:1,mobile:false})
 await send('Page.navigate',{url:'data:text/html;charset=utf-8,'+encodeURIComponent(page)})
 await sleep(1400)
 const s=await send('Page.captureScreenshot',{format:'png'})
 if(s&&s.data){fs.writeFileSync(OUT+'/preview.png',Buffer.from(s.data,'base64'));console.log('预览: assets/logo/preview.png')}
 ws.close();proc.kill()
})().catch(e=>{console.error('失败:',e.message);process.exit(1)})
