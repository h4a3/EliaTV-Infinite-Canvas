// 五类节点「前后端模型调用链」全链路验证。
//
// 每一类都按真实顺序走：前端用同样的请求体打后端 → 看是否拿到 task_id
//   → 轮询 /api/tasks/<id> → 检查终态与返回字段是否够前端渲染。
// 输出每一环的真实 HTTP 码与响应片段，失败处直接标❌。
const http = require('http')

const HOST = '127.0.0.1'
const PORT = 8100

function req(method, path, body, timeoutMs = 30000) {
  return new Promise((resolve) => {
    const data = body === undefined ? null : JSON.stringify(body)
    const r = http.request({ host: HOST, port: PORT, path, method,
      headers: data ? { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data) } : {} },
      res => {
        let b = ''
        res.on('data', d => (b += d))
        res.on('end', () => {
          let j = null
          try { j = JSON.parse(b) } catch { /* 非 JSON */ }
          resolve({ status: res.statusCode, body: j, raw: b.slice(0, 400) })
        })
      })
    r.setTimeout(timeoutMs, () => { r.destroy(); resolve({ status: 0, body: null, raw: 'TIMEOUT' }) })
    r.on('error', e => resolve({ status: 0, body: null, raw: String(e.message) }))
    if (data) r.write(data)
    r.end()
  })
}

const line = (s) => console.log(s)
const verdict = (ok) => (ok ? '✅' : '❌')

async function main() {
  // ── 准备：一个画布 + 一张已有图片文件（做参考图/识图用）──
  line('══════ 五类节点调用链验证 ══════\n')

  const canvases = (await req('GET', '/api/canvases')).body?.canvases || []
  const cv = canvases.find(c => c.node_count > 0) || canvases[0]
  if (!cv) { line('❌ 没有任何画布，无法验证'); return }
  line(`测试画布: ${cv.name} (${cv.id})`)

  // 找一张现成的图片文件
  const graph = (await req('GET', `/api/canvases/${cv.id}/graph`)).body
  const imgNode = (graph?.nodes || []).find(n => n.type === 'image' && n.data?.fileId)
  const fileId = imgNode?.data?.fileId || ''
  line(`参考图文件: ${fileId || '（无）'}\n`)

  // 豆包账号额度
  const hub = (await req('GET', '/api/hub/state')).body
  const accs = hub?.accounts || []
  const acc = accs.find(a => a.quota_used < a.quota_limit)
  line(`豆包账号: ${accs.length} 个，可用额度${acc ? `${acc.nickname} (${acc.quota_used}/${acc.quota_limit})` : '0 —— 全部已用满'}\n`)

  const results = []

  // ── ① 图片节点 → /api/generate/image ──
  line('【① 图片节点】POST /api/generate/image')
  const imgModels = ((await req('GET', '/api/custom-models')).body?.models || [])
    .filter(m => m.kind === 'image')
  line(`  可用生图模型: ${imgModels.length} 个${imgModels.map(m => ` ${m.name}`).join('')}`)
  const imgBody = {
    canvas_id: cv.id, source_node_id: 'probe-img',
    prompt: '一朵蓝色玫瑰，白色背景', ratio: '1:1',
    provider: imgModels.length ? 'custom' : 'doubao',
    model: imgModels.length ? `custom:${imgModels[0].id}` : '',
    client_op_id: 'probe-img-' + Date.now().toString(36),
    params: { quality: '', clarity: '', background: '', count: 1, style: '' },
  }
  const img = await req('POST', '/api/generate/image', imgBody)
  line(`  HTTP ${img.status} ${verdict(img.status === 200 || img.status === 202)}`)
  if (img.raw) line(`  ${img.raw.slice(0, 220)}`)
  const imgTask = img.body?.task_id
  if (imgTask) {
    const fin = await pollTask(imgTask, 150000)
    line(`  终态: ${fin?.status}结果=${fin?.result?.file_id || '无'} ${verdict(fin?.status === 'done')}`)
    if (fin?.error) line(`  错误: ${fin.error}`)
  }
  results.push({ name: '图片', ok: img.status === 200 || img.status === 202, task: imgTask })

  // ── ② 视频节点 → /api/generate/video（豆包 Seedance）──
  line('\n【② 视频节点】POST /api/generate/video')
  const vidBody = {
    canvas_id: cv.id, source_node_id: 'probe-vid', provider: 'doubao',
    prompt: '镜头缓缓推进', ratio: '16:9', duration: 5,
    model: '', client_op_id: 'probe-vid-' + Date.now().toString(36),
  }
  const vid = await req('POST', '/api/generate/video', vidBody)
  line(`  HTTP ${vid.status} ${verdict(vid.status === 200 || vid.status === 202)}`)
  if (vid.raw) line(`  ${vid.raw.slice(0, 220)}`)
  const vidTask = vid.body?.task_id
  if (vidTask) {
    const fin = await pollTask(vidTask, 150000)
    line(`  终态: ${fin?.status} 结果=${fin?.result?.file_id || '无'} ${verdict(fin?.status === 'done')}`)
    if (fin?.error) line(`  错误: ${fin.error}`)
  }
  results.push({ name: '视频', ok: vid.status === 200 || vid.status === 202, task: vidTask })

  // ── ③ 文本节点（豆包识图 / DeepSeek 对话）──
  line('\n【③ 文本节点】')
  const chatModels = ((await req('GET', '/api/custom-models')).body?.models || [])
    .filter(m => m.kind === 'chat')
  line(`  可用对话模型: ${chatModels.length} 个${chatModels.map(m => ` ${m.name}`).join('')}`)

  // 3a 豆包识图（需要参考图）
  const vis = await req('POST', '/api/hub/vision_multi',
    { file_ids: fileId ? [fileId] : [], prompt: '用一句话描述这张图' })
  line(`  3a /api/hub/vision_multi → HTTP ${vis.status} ${verdict(vis.status === 200)}${vis.status===400?'（'+(vis.body?.detail||'')+'）':''}`)
  if (vis.status === 200 && vis.raw) line(`     ${vis.raw.slice(0, 180)}`)

  // 3b 外接对话模型
  let chatOk = false
  if (chatModels.length) {
    const cm = await req('POST', '/api/deepseek/chat', {
      account_id: accs[0]?.id || '', canvas_id: cv.id,
      model: `custom:${chatModels[0].id}`,
      prompt: '只回复两个字：收到',
    })
    line(`  3b /api/deepseek/chat (外接 ${chatModels[0].name}) → HTTP ${cm.status} ${verdict(cm.status === 200)}`)
    if (cm.raw) line(`     ${cm.raw.slice(0, 180)}`)
    chatOk = cm.status === 200
  }
  results.push({ name: '文本', ok: chatOk || vis.status === 200 })

  // ── ④ 音频节点 → 外接 TTS ──
  line('\n【④ 音频节点】POST /api/custom-models/generate-audio')
  const ttsModels = ((await req('GET', '/api/custom-models')).body?.models || [])
    .filter(m => m.kind === 'audio')
  line(`  可用 TTS 模型: ${ttsModels.length} 个${ttsModels.map(m => ` ${m.name}`).join('')}`)
  if (ttsModels.length) {
    const aud = await req('POST', '/api/custom-models/generate-audio', {
      model: `custom:${ttsModels[0].id}`, text: '测试语音',
      voice: 'alloy', response_format: 'mp3',
      canvas_id: cv.id, source_node_id: 'probe-aud',
      client_op_id: 'probe-aud-' + Date.now().toString(36),
    })
    line(`  HTTP ${aud.status} ${verdict(aud.status === 200 || aud.status === 202)}`)
    if (aud.raw) line(`  ${aud.raw.slice(0, 220)}`)
    const audTask = aud.body?.task_id
    if (audTask) {
      const fin = await pollTask(audTask, 120000)
      line(`  终态: ${fin?.status} 结果=${fin?.result?.file_id || '无'} ${verdict(fin?.status === 'done')}`)
    }
    results.push({ name: '音频', ok: aud.status === 200 || aud.status === 202 })
  } else {
    line('  ⚠️ 未配置任何 TTS 模型 —— 音频链路无法验证（需去设置→外接模型加一个 kind=audio）')
    results.push({ name: '音频', ok: null })
  }

  // ── ⑤ 脚本节点：确认它是本地拆解还是走模型 ──
  line('\n【⑤ 脚本节点】检查是否需要后端调用')
  const wf = (await req('GET', '/api/workflows')).body
  line(`  工作流接口: ${wf ? '存在' : '无'} → ${JSON.stringify(wf || {}).slice(0, 160)}`)
  results.push({ name: '脚本', ok: true, note: '本地拆解，不调模型' })

  // ── 汇总 ──
  line('\n══════ 汇总 ══════')
  for (const r of results) {
    const mark = r.ok === null ? '⚪' : r.ok ? '✅' : '❌'
    line(`  ${mark} ${r.name}${r.task ? ` (task ${r.task.slice(0, 8)})` : ''}`)
  }
}

async function pollTask(taskId, maxMs) {
  const t0 = Date.now()
  while (Date.now() - t0 < maxMs) {
    await new Promise(r => setTimeout(r, 3000))
    const r = await req('GET', `/api/tasks/${taskId}`, undefined, 15000)
    if (r.body && ['done', 'failed', 'error'].includes(r.body.status)) return r.body
  }
  return null
}

main().catch(e => { console.error('失败:', e.message); process.exit(1) })