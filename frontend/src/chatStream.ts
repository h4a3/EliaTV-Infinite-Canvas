/**
 * AI 对话栏的流式对话客户端（SSE）。
 *
 * 为什么不用 `api.post`：那个是一次性拿到完整 JSON，而对话栏要的是
 * **「深度思考逐字吐出 → 正文逐字吐出 → 最后给 token 统计」**。
 * 所以这里手写 `fetch` + `ReadableStream` 逐帧解析 SSE。
 *
 * ⚠️ **不能用 EventSource**：它是 GET + 自带重连，SSE 帧里的 `data:` 前缀、
 * 多帧粘包、还有 `[DONE]` 结束标记都得自己处理，EventSource 反而帮不上。
 *
 * 后端事件类型见 backend/chat_stream.py 的注释：
 *   meta → reasoning* → delta* → usage → done（出错时多一个 error）
 */

export interface Usage {
  model?: string
  input_tokens: number
  output_tokens: number
  reasoning_tokens?: number
  total_tokens: number
  elapsed: number
  /** 首个 token 到的时间（ms）。null = 一个字都没吐出来 */
  first_token_ms: number | null
  tokens_per_sec: number | null
  /** true = 上游没给 usage，这几个数是按字符数估的，展示时要写「约」 */
  estimated: boolean
  /** 测不到速度时的原因（后台答得太快、一次性返回） */
  speed_note?: string
}

export interface StreamHandlers {
  /** 深度思考增量（一小段文字） */
  onReasoning?: (text: string) => void
  /** 正文增量 */
  onDelta?: (text: string) => void
  /** 一开始发，带模型名 */
  onMeta?: (model: string) => void
  /** 「达到长度上限被截断」这类提示 */
  onNotice?: (msg: string) => void
  /** 结束时的 token 统计 */
  onUsage?: (u: Usage) => void
  /** 出错（网络/后端/上游），此时 stream 已经结束 */
  onError?: (msg: string) => void
  /** 无论成功失败都会调用一次（成功时先于 onUsage 之后） */
  onDone?: () => void
}

export interface StreamReq {
  model: string
  prompt: string
  history?: { role: 'user' | 'assistant'; content: string }[]
  images?: { name?: string; mime?: string; b64: string }[]
  maxTokens?: number
  canvasId?: string
  signal?: AbortSignal
  /** 对话栏里用户**点选**的 Skill 文件路径（用户 2026-10-18）。
   *  ⚠️ 只在这里传、**不要**把 skill 正文拼进 prompt：
   *    正文由后端注入（有长度截断、按需读取文件），塞前端会把整份 md
   *    塞进每次请求体，还会随 history 一起翻倍。
   *    传了（含空数组）→ 后端按白名单注入；不传（undefined）→ 不注入。 */
  skillPaths?: string[]
}

/** 浏览器原生网络错误 → 人话。
 *
 *  Chrome 报 `Failed to fetch` / `network error`，Safari 报 `Load failed` ——
 *  它们都表示**连接在传输层就断了**（后端没来得及返回任何响应，或响应体读到一半断了），
 *  最常见的原因是服务刚重启、本机代理抖动、或网络切换。
 *  原样丢给用户只会让人以为是模型坏了，所以这里翻译一句能指导下一步的话。
 */
function friendlyNetErr(e: Error): string {
  const m = (e.message || '').trim()
  if (/failed to fetch|network ?error|load failed|fetch failed|connection aborted/i.test(m)) {
    return '连接中断（服务可能刚重启或网络波动），请重新发送'
  }
  return m || '网络错误'
}

/**
 * 发一条流式请求并逐帧回调。
 *
 * 返回一个 cancel 函数 —— 用户点「停止」时调它，会真的 abort 网络请求，
 * 而不是等后端跑完再丢弃结果（那样 token 白花了）。
 */
export function streamChat(req: StreamReq, h: StreamHandlers): () => void {
  const ac = new AbortController()
  // 外部也给了 signal（比如关面板）时，两个都听
  if (req.signal) req.signal.addEventListener('abort', () => ac.abort())

  ;(async () => {
    try {
      const r = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model: req.model,
          prompt: req.prompt,
          history: req.history || [],
          images: req.images || null,
          max_tokens: req.maxTokens || 4096,
          canvas_id: req.canvasId || '',
          // ⚠️ undefined 要原样发出去（JSON.stringify 会丢掉 undefined 的键），
          //    这样后端才能区分「不注入」和「注入空数组」两种语义。
          ...(req.skillPaths ? { skill_paths: req.skillPaths } : {}),
        }),
        signal: ac.signal,
      })
      if (!r.ok) {
        // 后端在响应之前就失败（参数错/没选模型）→ body 是 JSON 错误体
        let msg = `HTTP ${r.status}`
        try {
          const j = await r.json()
          if (j?.detail) msg = String(j.detail)
        } catch { /* 不是 JSON 就用状态码 */ }
        h.onError?.(msg)
        h.onDone?.()
        return
      }
      if (!r.body) {
        h.onError?.('浏览器不支持流式响应')
        h.onDone?.()
        return
      }

      const reader = r.body.getReader()
      const dec = new TextDecoder()
      let buf = ''
      let sawError = false

      // ⚠️ SSE 是「按 \n\n 分帧」，但网络包可能在任意位置断开一帧，
      // 所以要**留半帧在 buf 里**等下一段，lastIndexOf('\n\n') 找不到就是还没收全。
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        let cut: number
        while ((cut = buf.indexOf('\n\n')) >= 0) {
          const frame = buf.slice(0, cut)
          buf = buf.slice(cut + 2)
          for (const line of frame.split('\n')) {
            if (!line.startsWith('data:')) continue
            const payload = line.slice(5).trim()
            if (!payload || payload === '[DONE]') continue
            let ev: any
            try { ev = JSON.parse(payload) } catch { continue }
            switch (ev.type) {
              case 'meta': h.onMeta?.(ev.model || ''); break
              case 'reasoning': if (ev.text) h.onReasoning?.(ev.text); break
              case 'delta': if (ev.text) h.onDelta?.(ev.text); break
              case 'notice': if (ev.message) h.onNotice?.(ev.message); break
              case 'usage': h.onUsage?.(ev as Usage); break
              case 'error': sawError = true; h.onError?.(ev.message || '调用失败'); break
              default: break
            }
          }
        }
      }
      // 缓冲里可能还剩最后一帧没跟 \n\n
      if (buf.trim().startsWith('data:')) {
        const payload = buf.split('\n').find((l) => l.startsWith('data:'))!.slice(5).trim()
        if (payload && payload !== '[DONE]') {
          try {
            const ev = JSON.parse(payload)
            if (ev.type === 'usage') h.onUsage?.(ev as Usage)
          } catch { /* ignore */ }
        }
      }
      if (!sawError) {
        // 连 error 都没有却没吐过东西 —— 多半是被中途掐断
        h.onError?.('连接中断，没有收到完整回答')
      }
    } catch (e) {
      const err = e as Error
      // 用户主动停止不算错误
      if (err.name !== 'AbortError') h.onError?.(friendlyNetErr(err))
    } finally {
      h.onDone?.()
    }
  })()

  return () => ac.abort()
}

/** 测速：设置页「测速」按钮用。返回首字延迟与输出速度。 */
export async function probeSpeed(model: string): Promise<{
  ok: boolean
  error?: string
  model?: string
  first_token_ms?: number | null
  total_ms?: number
  output_tokens?: number
  tokens_per_sec?: number | null
  speed_note?: string
  estimated?: boolean
}> {
  const r = await fetch('/api/chat/speed', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model }),
  })
  const j = await r.json().catch(() => ({ ok: false, error: `HTTP ${r.status}` }))
  return j
}

/** 一键测速的结果（后端已按速度排好序） */
export interface SpeedRow {
  key: string
  name: string
  kind: string
  ok: boolean
  error?: string
  first_token_ms?: number | null
  total_ms?: number
  output_tokens?: number
  tokens_per_sec?: number | null
  speed_note?: string
  estimated?: boolean
}

/**
 * 一键测速：把一批模型并发测一遍（后端用信号量限流 4 路）。
 *
 * 传 `baseUrl` 就只测那个供应商下的模型；不传就测全部。
 * 串行测 10 个模型每个 5s 要 50s，用户会以为卡死 —— 所以必须走并发。
 */
export async function probeSpeedAll(opts: {
  baseUrl?: string; kind?: string; models?: string[]
}): Promise<{ ok: boolean; results: SpeedRow[]; message?: string }> {
  const r = await fetch('/api/chat/speed-all', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      base_url: opts.baseUrl || null,
      kind: opts.kind || '',
      models: opts.models && opts.models.length ? opts.models : null,
    }),
  })
  return r.json().catch(() => ({ ok: false, results: [] }))
}

/** token 统计的一行展示文案。「约」字只在估算时出现。 */
export function usageLine(u: Usage): string {
  const p = u.estimated ? '约 ' : ''
  const bits: string[] = []
  if (u.first_token_ms != null) bits.push(`首字 ${(u.first_token_ms / 1000).toFixed(1)}s`)
  bits.push(`${p}输入 ${u.input_tokens} tokens`)
  bits.push(`${p}输出 ${u.output_tokens} tokens`)
  if (u.reasoning_tokens) bits.push(`思考 ${p}${u.reasoning_tokens} tokens`)
  if (u.tokens_per_sec) bits.push(`${u.tokens_per_sec} tok/s`)
  bits.push(`耗时 ${u.elapsed.toFixed(1)}s`)
  return bits.join(' · ')
}
