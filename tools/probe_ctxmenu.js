const http=require('http')
const cdpList=()=>new Promise((res,rej)=>{http.get({host:'127.0.0.1',port:9888,path:'/json/list'},r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})}).on('error',rej)})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
;(async()=>{
  const d=await cdpList(); const t=d.find(x=>x.type==='page')
  const WS=require('ws'); const ws=new WS(t.webSocketDebuggerUrl,{perMessageDeflate:false,maxPayload:256e6})
  let id=0; const pend=new Map()
  const send=(m,p)=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p||{}}))})
  ws.on('message',raw=>{let m;try{m=JSON.parse(raw.toString())}catch{return} if(m.id&&pend.has(m.id)){pend.get(m.id)(m.result);pend.delete(m.id)}})
  await new Promise(r=>ws.on('open',r))
  const ev=async e=>{const a=await send('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});return a&&a.result?a.result.value:(a&&a.exceptionDetails?('异常:'+a.exceptionDetails.text):undefined)}

  const list=await new Promise(r=>http.get('http://127.0.0.1:8100/api/canvases',x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>r(JSON.parse(b)))}))
  const cv=list.canvases.find(c=>c.node_count>0)||list.canvases[0]
  console.log('画布:', cv.name)
  await send('Page.navigate',{url:`http://127.0.0.1:8100/#/c/${cv.id}`})
  await sleep(6000)
  console.log('textarea 数量:', await ev('document.querySelectorAll("textarea").length'))
  console.log('contenteditable 数量:', await ev('document.querySelectorAll("[contenteditable=true]").length'))

  // 在第一个 textarea 里写入测试文字并选中一部分
  const setup = `(function(){
    var ta=document.querySelector('textarea'); if(!ta) return 'no-textarea';
    ta.focus();
    ta.value='hello ELIA world';
    ta.dispatchEvent(new Event('input',{bubbles:true}));
    ta.setSelectionRange(0,5);
    return 'ok len='+ta.value.length;
  })()`
  console.log('准备输入框:', await ev(setup))

  // 触发右键菜单
  console.log('触发右键:', await ev(`(function(){
    var ta=document.querySelector('textarea'); if(!ta) return 'no-ta';
    var r=ta.getBoundingClientRect();
    ta.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:r.left+20,clientY:r.top+10}));
    return 'fired';
  })()`))
  await sleep(600)
  console.log('菜单项:', await ev(`[...document.querySelectorAll('button')].map(b=>b.innerText.trim()).filter(x=>['复制','剪切','粘贴','全选'].includes(x)).join(' | ')`))
  console.log('复制按钮可点:', await ev(`(function(){
    var b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='复制');
    return b? String(!b.disabled):'无';
  })()`))

  // 点复制
  await ev(`[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='复制')?.click()`)
  await sleep(800)
  console.log('复制后剪贴板:', await ev('window.eliaDesktop.clipboard.readText()'))

  // 重新右键 → 点全选 → 检查复制是否变成可点
  await ev(`(function(){
    var ta=document.querySelector('textarea');
    ta.setSelectionRange(0,0);
    var r=ta.getBoundingClientRect();
    ta.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:r.left+20,clientY:r.top+10}));
    return 1;
  })()`)
  await sleep(500)
  console.log('未选中时 复制可点:', await ev(`(function(){var b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='复制');return b?String(!b.disabled):'无'})()`))
  await ev(`[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='全选')?.click()`)
  await sleep(600)
  console.log('全选后 复制可点:', await ev(`(function(){var b=[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='复制');return b?String(!b.disabled):'无'})()`))
  console.log('全选内容:', await ev(`(function(){var ta=document.querySelector('textarea');return ta.value.slice(ta.selectionStart,ta.selectionEnd)})()`))

  // 点复制 → 再点粘贴验证
  await ev(`[...document.querySelectorAll('button')].find(x=>x.innerText.trim()==='复制')?.click()`)
  await sleep(600)
  console.log('全选复制后剪贴板:', await ev('window.eliaDesktop.clipboard.readText()'))
  ws.close()
})().catch(e=>console.log('失败:',e.message))
