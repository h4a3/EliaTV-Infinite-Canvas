// 参考图鉴板块：RuiC-PoseAtlas（HRuiCcc/RuiC-PoseAtlas）。
//
// 用户 2026-11-12：「从 GitHub 寻找 RuiC-PoseAtlas 这个项目加入到风格库成一个板块」
//               +「我记得还能添加衣服的」+「能一键插入画布」。
//
// 上游内容：
//   · 姿态 288 组 × 5 视角（front / high / low / side / diagonal）—— 人台线稿
//   · 衣装 1407 套 × 8 分类（春夏秋冬…）—— 无人物试衣图
//
// ⚠️ 图片全部走后端 `/api/refs/img?p=...` 代理：
//   上游在 GitHub（约 800MB），国内直连基本不可用；后端首次拉一次落盘，之后读磁盘。
import { useEffect, useMemo, useState } from 'react'
import { Check, Loader2, Shirt, UserRound } from 'lucide-react'

/** onInsert 只需要 id/name（Editor 用它命名文件 + 弹提示），其余字段不用管 */
export interface InsertRef { id: string; name: string }

interface PoseVariant { angle: string; thumb: string; full: string }
interface PoseItem {
  id: string; no: string; series: string; category: string
  name: string; nameEn: string; variants: PoseVariant[]
}
interface CostumeItem {
  id: string; cat: string; group: string; color: string; main: string
  tags: string[]; thumb: string; image: string
}
interface CostumeCat { key: string; name: string; count: number }

/** 角度 → 中文（上游是英文 key） */
const ANGLE_ZH: Record<string, string> = {
  front: '正面', high: '俯视', low: '仰视', side: '侧面', diagonal: '斜侧',
}

const prox = (p: string) => `/api/refs/img?p=${encodeURIComponent(p)}`

/** 每批渲染多少张。
 *  ⚠️ 用户 2026-11-12：「低配电脑也要流畅」——
 *     1407 套衣装、288 组姿态**都不能一次全铺**（每个卡片都带 <img>，
 *     低配机渲染几百张就会卡住滚动）。分批 + loading="lazy" 双保险。 */
const PAGE = 60
const POSE_PAGE = 48

export default function RefAtlasBoard({ kind, onInsert }: {
  kind: 'poses' | 'costumes'
  onInsert?: (style: InsertRef, url: string) => void
}) {
  const [poses, setPoses] = useState<PoseItem[]>([])
  const [costumes, setCostumes] = useState<CostumeItem[]>([])
  const [cats, setCats] = useState<CostumeCat[]>([])
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState('')
  const [q, setQ] = useState('')
  const [cat, setCat] = useState('')          // 衣装分类；空 = 全部
  const [limit, setLimit] = useState(kind === 'poses' ? POSE_PAGE : PAGE)
  /** 姿态：当前展开 5 个角度的那一组 */
  const [openPose, setOpenPose] = useState('')
  const [picked, setPicked] = useState('')    // 刚插入的 id（打勾反馈）

  useEffect(() => {
    let alive = true
    setLoading(true); setErr('')
    fetch(`/api/refs/atlas?kind=${kind}`)
      .then((r) => r.json())
      .then((d: any) => {
        if (!alive) return
        if (d?.detail) { setErr(String(d.detail)); return }
        if (kind === 'poses') setPoses(Array.isArray(d?.items) ? d.items : [])
        else { setCostumes(Array.isArray(d?.items) ? d.items : []); setCats(Array.isArray(d?.categories) ? d.categories : []) }
      })
      .catch((e) => { if (alive) setErr(String(e)) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [kind])

  /* 切分类/搜索时把「加载更多」的进度重置，否则滚到一半突然又长出几百张 */
  useEffect(() => { setLimit(kind === 'poses' ? POSE_PAGE : PAGE) }, [cat, q, kind])

  const poseList = useMemo(() => {
    const kw = q.trim().toLowerCase()
    if (!kw) return poses
    return poses.filter((p) =>
      p.name.toLowerCase().includes(kw) || p.nameEn.toLowerCase().includes(kw)
      || p.no.toLowerCase().includes(kw) || p.category.includes(kw))
  }, [poses, q])

  const costumeList = useMemo(() => {
    const kw = q.trim().toLowerCase()
    return costumes.filter((c) => {
      if (cat && c.cat !== cat) return false
      if (!kw) return true
      return c.id.toLowerCase().includes(kw) || c.tags.some((t) => t.toLowerCase().includes(kw))
    })
  }, [costumes, cat, q])

  const insert = (id: string, name: string, path: string) => {
    if (!onInsert || !path) return
    onInsert({ id, name }, prox(path))
    setPicked(id)
    setTimeout(() => setPicked(''), 1600)
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-[12.5px] text-[var(--c-fg-5)]">
        <Loader2 size={15} className="mr-2 animate-spin" />
        {kind === 'poses' ? '正在加载姿态图鉴…' : '正在加载衣装图鉴…'}
      </div>
    )
  }
  if (err) {
    return (
      <div className="mx-auto max-w-[460px] rounded-xl bg-[var(--c-warn-bg)] px-3 py-2 text-[12px] leading-5 text-[var(--c-warn)]">
        图鉴拉取失败：{err}
        <div className="mt-1 text-[11px] opacity-80">
          后端需要能访问 cdn.jsdelivr.net；首次拉取成功后会自动缓存到本地。
        </div>
      </div>
    )
  }

  /* ── 姿态 ─────────────────────────────────────────────────────── */
  if (kind === 'poses') {
    return (
      <>
        {/* AGENTS.md 6：「让布局本身发挥解释作用」——
            卡片是 button（可点）、展开后自带角度标签，这里只留数量，不再写操作教学。 */}
        <div className="mb-2 flex items-center gap-1.5 text-[11.5px] text-[var(--c-fg-4)]">
          <UserRound size={13} />
          <span className="tabular-nums">{poseList.length}</span>
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6">
          {poseList.slice(0, limit).map((p) => {
            const front = p.variants.find((v) => v.angle === 'front') || p.variants[0]
            const isOpen = openPose === p.id
            const done = picked === p.id
            return (
              <div key={p.id} className="group">
                <button
                  onClick={() => { setOpenPose(isOpen ? '' : p.id); if (!isOpen) insert(p.id, p.name, front?.full || '') }}
                  title={isOpen ? '收起视角' : '插入正面视角（再点可挑其它角度）'}
                  className="relative block w-full overflow-hidden rounded-xl border border-[var(--c-border)] bg-[var(--c-surface-2)] transition hover:border-[var(--c-accent)]">
                  <div className="aspect-[3/4] w-full">
                    {front?.thumb && (
                      <img src={prox(front.thumb)} alt={p.name} loading="lazy"
                           className="h-full w-full object-cover transition group-hover:scale-[1.03]" />
                    )}
                  </div>
                  {done && (
                    <span className="absolute right-1.5 top-1.5 rounded-full bg-[var(--c-accent)] p-1 text-[var(--c-on-accent)]">
                      <Check size={11} />
                    </span>
                  )}
                  <span className="absolute left-1.5 top-1.5 rounded bg-black/55 px-1.5 py-0.5 text-[10px] text-white">
                    {p.category} · {p.no}
                  </span>
                </button>
                <div className="mt-1 truncate text-[11.5px] text-[var(--c-fg-2)]" title={p.name}>
                  {p.name}
                </div>
                {/* 5 个角度：点哪个插哪个 */}
                {isOpen && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {p.variants.map((v) => (
                      <button key={v.angle}
                              onClick={() => insert(p.id, `${p.name}·${ANGLE_ZH[v.angle] || v.angle}`, v.full || v.thumb)}
                              className="rounded border border-[var(--c-border)] px-1.5 py-0.5 text-[10.5px] text-[var(--c-fg-3)] transition hover:border-[var(--c-accent)] hover:text-[var(--c-accent-text)]">
                        {ANGLE_ZH[v.angle] || v.angle}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )
          })}
        </div>
        {poseList.length > limit && (
          <div className="mt-3 flex justify-center">
            <button onClick={() => setLimit((n) => n + POSE_PAGE)}
                    className="rounded-lg border border-[var(--c-border)] px-4 py-1.5 text-[12px] text-[var(--c-fg-3)] transition hover:border-[var(--c-accent)] hover:text-[var(--c-accent-text)]">
              更多 · {poseList.length - limit}
            </button>
          </div>
        )}
      </>
    )
  }

  /* ── 衣装 ─────────────────────────────────────────────────────── */
  return (
    <>
      <div className="mb-2 flex flex-wrap items-center gap-1">
        <button onClick={() => setCat('')}
                className={`shrink-0 rounded-full px-2.5 py-1 text-[12px] transition ${
                  !cat ? 'bg-[var(--c-info-bg)] font-medium text-[var(--c-accent-text)]'
                       : 'text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]'}`}>
          全部 · {costumes.length}
        </button>
        {cats.map((c) => (
          <button key={c.key} onClick={() => setCat(c.key)}
                  className={`shrink-0 rounded-full px-2.5 py-1 text-[12px] transition ${
                    cat === c.key ? 'bg-[var(--c-info-bg)] font-medium text-[var(--c-accent-text)]'
                                  : 'text-[var(--c-fg-4)] hover:bg-[var(--c-hover)]'}`}>
            {c.name} · {c.count}
          </button>
        ))}
      </div>
      {/* 同上：数量交给布局，操作说明交给交互本身 */}
      <div className="mb-2 flex items-center gap-1.5 text-[11.5px] text-[var(--c-fg-4)]">
        <Shirt size={13} />
        <span className="tabular-nums">{costumeList.length}</span>
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6">
        {costumeList.slice(0, limit).map((c) => {
          const done = picked === c.id
          return (
            <div key={c.id} className="group">
              <button onClick={() => insert(c.id, `衣装 ${c.id}`, c.image || c.thumb)}
                      title={c.tags.join(' / ') || c.id}
                      className="relative block w-full overflow-hidden rounded-xl border border-[var(--c-border)] bg-[var(--c-surface-2)] transition hover:border-[var(--c-accent)]">
                <div className="aspect-[3/4] w-full">
                  {c.thumb && (
                    <img src={prox(c.thumb)} alt={c.id} loading="lazy"
                         className="h-full w-full object-cover transition group-hover:scale-[1.03]" />
                  )}
                </div>
                {done && (
                  <span className="absolute right-1.5 top-1.5 rounded-full bg-[var(--c-accent)] p-1 text-[var(--c-on-accent)]">
                    <Check size={11} />
                  </span>
                )}
                <span className="absolute left-1.5 top-1.5 rounded bg-black/55 px-1.5 py-0.5 text-[10px] text-white">
                  {c.id}
                </span>
              </button>
              <div className="mt-1 truncate text-[11.5px] text-[var(--c-fg-2)]">{c.main || c.group}</div>
            </div>
          )
        })}
      </div>
      {costumeList.length > limit && (
        <div className="mt-3 flex justify-center">
          <button onClick={() => setLimit((n) => n + PAGE)}
                  className="rounded-lg border border-[var(--c-border)] px-4 py-1.5 text-[12px] text-[var(--c-fg-3)] transition hover:border-[var(--c-accent)] hover:text-[var(--c-accent-text)]">
            更多 · {costumeList.length - limit}
          </button>
        </div>
      )}
    </>
  )
}
