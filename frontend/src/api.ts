// 统一 API 客户端
const base = ''

async function handle(resp: Response) {
  if (!resp.ok) {
    let detail: unknown = `HTTP ${resp.status}`
    try {
      const j = await resp.json()
      detail = j.detail ?? j.error ?? JSON.stringify(j).slice(0, 300)
    } catch { /* ignore */ }
    // detail 可能是**对象**（典型是 409 冲突体 {error, serverRevision, yourRevision}）。
    // 直接 new Error(对象) 会把信息丢光：String(err) 只剩 "[object Object]"，
    // 而且调用方拿不到 serverRevision，就没法自动对齐版本号重试。
    // 所以展示用文本走 message，原始结构挂到 err.detail 上。
    const text = typeof detail === 'string'
      ? detail
      : ((detail as { error?: string } | null)?.error || JSON.stringify(detail))
    const err = new Error(text) as Error & { detail?: unknown; status?: number }
    err.detail = detail
    /* ⚠️ 把 HTTP 状态码也挂上（2026-10-23）：
       「提交结果是否未知」要按状态码判断（网络失败/408/5xx = 未知，不能重发），
       只靠 message 文本判断会把 500 和 400 混为一谈。 */
    err.status = resp.status
    throw err
  }
  return resp.json()
}

export const api = {
  get: (url: string) => fetch(base + url).then(handle),
  post: (url: string, body?: unknown) =>
    fetch(base + url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    }).then(handle),
  /** init 可传 keepalive：页面卸载时浏览器仍会把请求发完（Vite 默认不暴露这个字段） */
  put: (url: string, body: unknown, init?: RequestInit) =>
    fetch(base + url, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      ...init,
    }).then(handle),
  patch: (url: string, body: unknown) =>
    fetch(base + url, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).then(handle),
  del: (url: string) => fetch(base + url, { method: 'DELETE' }).then(handle),
  upload: async (file: File, kind: 'image' | 'audio' | 'video') => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('kind', kind)
    return fetch(base + '/api/files', { method: 'POST', body: fd }).then(handle)
  },
}

export const fileRaw = (id: string) => `${base}/api/files/${id}/raw`
