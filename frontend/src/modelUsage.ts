/**
 * 模型使用频率统计 —— 决定新建节点的**推荐模型**。
 *
 * 背景：原来新建图片节点直接用设置页配的「默认生图模型」，
 * 但用户实际最常用的往往不是它。现在改成**按真实使用情况推荐**：
 * 生成成功一次就记一次，新建节点时选**上次用过的那个**（用户 2026-10-21 明确要求）。
 *
 * 存储：localStorage（纯本地、无需后端）。
 * 结构：{ [modelKey]: { n: 次数, last: 最后使用时间戳 } }
 */

const USAGE_KEY = 'ic-model-usage'

type Bucket = { n: number; last: number }
type Store = Record<string, Bucket>

function read(): Store {
  try {
    const raw = localStorage.getItem(USAGE_KEY)
    if (!raw) return {}
    const obj = JSON.parse(raw)
    return obj && typeof obj === 'object' ? (obj as Store) : {}
  } catch {
    return {}
  }
}

function write(s: Store) {
  try {
    localStorage.setItem(USAGE_KEY, JSON.stringify(s))
  } catch {
    /* 隐私模式/写满时忽略：推荐只是锦上添花，失败不影响生成 */
  }
}

/** 记一次使用（生成成功时调用） */
export function markModelUsed(model: string) {
  if (!model) return
  const s = read()
  const b = s[model] || { n: 0, last: 0 }
  b.n += 1
  b.last = Date.now()
  s[model] = b
  write(s)
}

/**
 * 推荐模型：在候选集合里挑使用次数最多的。
 *
 * @param candidates 可选模型集合（内置 + 外接），用于过滤掉已删除的模型
 * @param fallback   没有任何历史时的兜底（设置页配置的默认模型）
 */
export function recommendModel(candidates: string[], fallback: string): string {
  const s = read()
  let best = ''
  let bestLast = 0
  /* ⚠️⚠️ 用户 2026-10-21：「根据用户上次使用的是什么模型，下次推荐的就是什么模型」。
     原来是**按累计次数**推荐（用得最多的那个）→ 用户偶尔想换一个模型，
     新建节点却总被拽回最常用的那个，像是"改不掉默认值"。
     ✅ 改成**按最后一次使用时间**推荐：谁最近用过就推谁，
        次数只在同一秒用时作为并列裁决。 */
  for (const key of candidates) {
    const b = s[key]
    if (!b || b.n <= 0) continue
    if (b.last > bestLast) { best = key; bestLast = b.last }
  }
  if (best) return best
  // 没有任何使用历史 → 回落设置项；设置项不在候选里则取第一个
  return candidates.includes(fallback) ? fallback : (candidates[0] || fallback)
}

/** 某模型的使用次数（设置页可展示「你已用它生成 N 次」） */
export function modelUsageCount(model: string): number {
  return read()[model]?.n || 0
}

/** 清空统计（设置页「重置推荐」用） */
export function resetModelUsage() {
  try { localStorage.removeItem(USAGE_KEY) } catch { /* ignore */ }
}