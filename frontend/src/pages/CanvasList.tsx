import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Boxes,
  ChevronRight,
  FolderOpen,
  Globe,
  Home,
  ImageIcon,
  Pencil,
  Plus,
  Film,
  Music,
  Clock,
  Link2,
  Search,
  SettingsIcon,
  Sparkles,
  Trash2,
  Clapperboard,
  AudioLines,
  Share2,
  ArrowRight,
} from 'lucide-react'
import { api, fileRaw } from '../api'
import DesktopWindowBar from '../components/DesktopWindowBar'
import EliaLogo from '../components/EliaLogo'
import MediaDetailModal from '../components/MediaDetailModal'
import AgentPage from '../components/AgentPage'
import { useApp } from '../store'
import { useConfirm } from '../useConfirm'

interface CanvasRow {
  id: string
  name: string
  node_count: number
  created_at: string
  updated_at: string
  ratio?: string
  /** 所属项目（工作区名）。空 = 不属于任何项目（老画布）。*/
  workspace?: string
  /** 1 = 属于工作区体系（工作区里新建的画布）。
   *  ⚠️ 这些画布**不出现在列表页**（用户 2026-10-25：「不创建在主界面的最近项目里面，
   *     只显示在新建的这个画布里面」）—— 它们只活在画布页左上角③的下拉里。 */
  ws_flag?: number
}

// 比例取自 LibTV 官方配置面板的真实枚举（抓 liblib.tv 首页 JSON 得出）：
//   ratio.enum = ["auto","1:1","9:16","16:9","3:4","4:3","3:2","2:3"]，default "16:9"
const RATIOS = ['16:9', '9:16', '1:1', '4:3', '3:4', '3:2', '2:3'] as const
type Ratio = typeof RATIOS[number] | 'auto'

export default function CanvasList() {
  const [canvases, setCanvases] = useState<CanvasRow[]>([])
  const [creating, setCreating] = useState(false)
  const [keyword, setKeyword] = useState('')
  const [sort, setSort] = useState<'updated' | 'name' | 'nodes'>('updated')
  const [nav, setNav] = useState('home')
  /* 画布页左上角菜单「全部项目」会写这个标记（跨页面跳转时用）*/
  useEffect(() => {
    try {
      const want = sessionStorage.getItem('lbv-pending-nav')
      if (want) { sessionStorage.removeItem('lbv-pending-nav'); setNav(want) }
    } catch { /* ignore */ }
  }, [])
  const [newRatio] = useState<Ratio>('16:9')   // 新建画布时的默认画幅（写进后端，节点按它排布）
  const setSettingsOpen = useApp((s) => s.setSettingsOpen)
  const setSettingsTab = useApp((s) => s.setSettingsTab)
  const loadSettings = useApp((s) => s.loadSettings)
  /* 删除确认弹窗。`onOk` 存在 state 里，所以弹窗打开时即使列表刷新了，
     那个待删的 id 也不会丢。 */
  const askConfirm = useConfirm()

  /* ⚠️ 列表页**要显示**工作区里的画布（用户 2026-10-25 后续要求：
     「有项目的收成项目卡片」）—— 它们不是单独一张画布卡片，而是聚合成
     一张**项目卡片**（标题=项目名，封面=项目里第一张画布，点进去打开画布 1）。 */
  const load = () => api.get('/api/canvases')
    .then((r) => setCanvases(r.canvases || []))
  useEffect(() => { load(); loadSettings() }, [])

  /* 新建画布的默认名：画布 1 / 画布 2 …（用户 2026-10-25：「默认名字是画布1」）。
     只认「画布 + 数字」这种命名，老的「画布 2026/10/25」不算进去。 */
  const nextCanvasName = () => {
    let max = 0
    for (const c of canvases) {
      const m = /^画布\s*(\d+)$/.exec((c.name || '').trim())
      if (m) max = Math.max(max, Number(m[1]))
    }
    return `画布 ${max + 1}`
  }
  /* ⚠️ 用户 2026-11-07：「每新建一个项目默认画布 1，点＋才建画布 2，以此类推，
     每一个画布都是独立的」。
     ⇒ **每次新建都必须开一个新工作区**，画布名交给服务端按「同工作区内最大号+1」算。
     只在空工作区里堆画布的话：编号会跟历史数据连在一起（实测点开看到的是「画布 4」），
     也不会有「项目」这一层，和用户的心智不符。 */
  const nextWorkspaceName = () => {
    let max = 0
    for (const c of canvases) {
      const w = (c.workspace || '').trim()
      const m = /^未命名工作区\s*(\d+)$/.exec(w)
      if (m) max = Math.max(max, Number(m[1]))
      if (w === '未命名工作区') max = Math.max(max, 1)
    }
    return `未命名工作区 ${max + 1}`
  }

  const create = (preset?: string) => {
    setCreating(true)
    /* workspace 非空 + in_workspace → 这张画布是「新项目」的第一张，
       服务端在该工作区里找不到已有画布 → 名字自然是「画布 1」。
       快捷入口（视频生成/图片生成…）用功能名当**工作区名**，画布照样是「画布 1」。 */
    const ws = preset || nextWorkspaceName()
    api.post('/api/canvases', { ratio: newRatio, workspace: ws, in_workspace: true, auto_name: true })
      .then((c) => { window.location.hash = `#/c/${c.id}` })
      .finally(() => setCreating(false))
  }

  /* ⚠️ 快捷入口：建画布时**顺手预置好对应节点**（用户 2026-10-20：
   *   「视频生成点击自动创建一个新画布并生成一个视频节点，以此类推」）。
   * 用户点一下就别再空着手进画布 —— 进去时该有的输入位已经在那里了。
   * ⚠️ 必须等画布先建好再 PUT graph（graph 是挂在画布 id 上的），
   *    所以这里是两次请求串联，不是一条。
   */
  const QUICK_STARTS = [
    { key: 'video',  label: '视频生成', Icon: Film,        node: 'video' },
    { key: 'image',  label: '图片生成', Icon: ImageIcon,   node: 'image' },
    { key: 'audio',  label: '音频生成', Icon: AudioLines,  node: 'audio' },
    { key: 'script', label: '剧本生成', Icon: Clapperboard, node: 'text' },
    /* ⚠️ 智能剪辑**保留原行为**（用户 2026-10-20 明确要求）：
       它不是"预置一个节点"，而是进入剪辑工作流，所以只建空画布。 */
    { key: 'clip',   label: '智能剪辑', Icon: Sparkles,    node: '' },
  ] as const

  const quickStart = (key: string) => {
    const q = QUICK_STARTS.find((x) => x.key === key)
    if (!q) return create()
    setCreating(true)
    /* ⚠️ **名字里不要再拼日期**（用户 2026-10-20 对比 LibTV）：
       原来叫「视频生成 2026/10/20」，而卡片下方本来就显示日期 → 重复。
       LibTV 的标题是干净的「未命名项目 / 未命名」。
       ✅ 这里用功能名（比"未命名"更有信息量），日期交给下方那行。 */
    const name = q.label
    /* 同样开新工作区（工作区名 = 功能名），画布名统一「画布 1」 */
    api.post('/api/canvases', { ratio: newRatio, workspace: name, in_workspace: true, auto_name: true })
      .then(async (c) => {
        if (q.node) {
          /* ⚠️⚠️ 两个细节（用户 2026-10-20 连续两次反馈）：
           *
           * ① `meta.touched` **不能置 true**。
           *    文本节点的空态引导菜单（截图里的「尝试: 自己编写内容 / 文生视频 /
           *    图片反推提示词 / 文字生音乐」）判据是 **`!touched`**；
           *    一旦 touched=true 就直接进**编辑态**（一个光秃秃的输入框），
           *    正是用户报的「应该是那一堆选项，而不是自己编写内容」。
           *    ✅ 留空 → 空态引导菜单正常显示。
           *
           * ② `width/height` 必须给 **null**（自适应），别写死 340。
           *    写死宽度会让文本节点变成 340×340 的方块，和它自己内部的
           *    布局规则（默认正方形、编辑态才压到 210）打架。
           */
          await api.put(`/api/canvases/${c.id}/graph`, {
            nodes: [{
              id: `qs_${Date.now().toString(36)}`,
              type: q.node,
              position: { x: -180, y: -160 },
              data: { title: '', content: '', fileId: null, meta: {},
                      width: null, height: null },
            }],
            edges: [],
            viewport: { x: 780, y: 440, zoom: 0.85 },
            baseRevision: 0,
          })
        }
        window.location.hash = `#/c/${c.id}`
      })
      .finally(() => setCreating(false))
  }

  const remove = async (c: { canvasId: string; name: string; isProject: boolean }, e: React.MouseEvent) => {
    e.stopPropagation()
    const id = c.canvasId
    // ⚠️ 原来这里用原生 confirm()：样式由系统决定、标题带「127.0.0.1:8100 显示」、
    //    按钮顺序还是「确定 / 取消」，和 LibTV 的「取消 / 确认」相反。
    //    现在改成 ConfirmDialog（不可逆操作一律用它）。
    askConfirm.confirm({
      title: c.isProject ? '删除项目' : '删除画布',
      message: c.isProject
        ? `确定要删除「${c.name}」吗？该项目下的所有画布与节点内容将一并删除，且无法恢复。`
        : `确定要删除「${c.name}」吗？该画布的节点内容将一并删除，且无法恢复。`,
      onOk: async () => {
        /* 项目 → group=1 整组删；单张画布 → 只删这张 */
        await api.del(`/api/canvases/${id}${c.isProject ? '?group=1' : ''}`)
        load()
      },
    })
  }

  /* 重命名：也走 ConfirmDialog 的**输入模式**。
   * ⚠️ 原来用原生 prompt()：标题栏带「127.0.0.1:8100 显示」、样式是系统级的，
   *    和周围的弹窗完全不是一套皮肤。现在用同一套弹窗 + 输入框。 */
  const rename = (c: { canvasId: string; name: string; isProject: boolean }, e: React.MouseEvent) => {
    e.stopPropagation()
    askConfirm.confirm({
      title: c.isProject ? '重命名项目' : '重命名画布',
      message: c.isProject ? '给这个项目起个新名字。' : '给这张画布起个新名字。',
      okText: '保存',
      input: { defaultValue: c.name, placeholder: c.isProject ? '项目名称' : '画布名称' },
      onOk: async (value) => {
        const n = (value || '').trim()
        if (!n || n === c.name) return
        /* ⚠️ 用 **PATCH**，不是 PUT —— 后端改名走 `PATCH /api/canvases/{id}`
           （`PUT` 只有 `/{id}/graph` 那个存图版本）。
           之前误写成 PUT → 404 → 前端没 catch、界面毫无反应，
           用户看到的是「点重命名没动静」（一直存在的旧 bug）。 */
        /* 项目改名 → 改**工作区名**（该项目下所有画布一起改） */
        if (c.isProject) {
          await api.patch('/api/canvases/workspace', { frm: c.name, to: n })
        } else {
          await api.patch(`/api/canvases/${c.canvasId}`, { name: n })
        }
        load()
      },
    })
  }

  /* ⚠️ 封面必须放 **state**，不能只写 ref。
     以前是 `useRef` + 异步填充 —— ref 变化不触发重渲染，首屏拉回来的封面**不会出现**，
     要点一次「项目」或别的入口再回首页（触发一次重渲染）才显示出来。
     用户实测就是这个：首屏缩略图空白。 */
  const [covers, setCovers] = useState<Record<string, string>>({})
  /* ── 资产页（用户 2026-10-18：1:1 对齐 LibTV 的资产布局）──
     数据与素材库同源（/api/files）：按日期分组、按类型筛选，右侧是统计栏。 */
  const [assets, setAssets] = useState<{ id: string; name: string; kind: string; size: number; created_at: string }[]>([])
  /* ⚠️ 2026-10-21 用户：「主界面资产生成历史点击图片后出现（详情面板）而不是直接下载图片」
     —— 之前点缩略图是 window.open(fileRaw(f.id))，等于直接开/下载原图。 */
  const [detailFileId, setDetailFileId] = useState<string | null>(null)
  const reloadAssets = () => {
    api.get('/api/files').then((r) => setAssets(r.files || [])).catch(() => { /* ignore */ })
  }
  const [assetType, setAssetType] = useState<'all' | 'image' | 'video' | 'audio'>('all')
  useEffect(() => {
    if (nav !== 'asset') return
    api.get('/api/files')
      .then((r) => setAssets(r.files || []))
      .catch(() => setAssets([]))
  }, [nav])
  const assetCounts = useMemo(() => ({
    all: assets.length,
    image: assets.filter((a) => a.kind === 'image').length,
    video: assets.filter((a) => a.kind === 'video').length,
    audio: assets.filter((a) => a.kind === 'audio').length,
  }), [assets])
  /** 类型筛选 + 按日期分组（最新在前），和原版一样一组一个日期标题 */
  const assetGroups = useMemo(() => {
    const list = assetType === 'all' ? assets : assets.filter((a) => a.kind === assetType)
    const map = new Map<string, typeof list>()
    for (const a of list) {
      const d = (a.created_at || '').slice(0, 10)
      if (!map.has(d)) map.set(d, [])
      map.get(d)!.push(a)
    }
    return [...map.entries()].sort((x, y) => y[0].localeCompare(x[0]))
  }, [assets, assetType])

  const coversRef = useRef<Record<string, string>>({})   // 只用来去重，避免重复请求
  useEffect(() => {
    let cancelled = false
    ;(async () => {
      const fresh: Record<string, string> = {}
      for (const c of canvases) {
        if (coversRef.current[c.id]) continue
        try {
          const g = await api.get(`/api/canvases/${c.id}/graph`)
          if (cancelled) return
          const firstImg = (g.nodes || []).find(
            (n: any) => n.type === 'image' && n.data?.fileId)
          if (firstImg) fresh[c.id] = firstImg.data.fileId
        } catch { /* ignore */ }
      }
      if (cancelled || !Object.keys(fresh).length) return
      coversRef.current = { ...coversRef.current, ...fresh }
      setCovers((prev) => ({ ...prev, ...fresh }))
    })()
    return () => { cancelled = true }
  }, [canvases])

  /* ── 列表条目：项目卡片 + 独立画布卡片 ──────────────────────────────
     · ws_flag=1 且有 workspace 的画布 → 聚成**一张项目卡片**
       （标题 = 项目名；封面 = 项目里「画布 1」那张；点进去打开画布 1）
     · 其它（老画布 / 没归项目的）→ 仍按**画布**单独一张卡片
     用户 2026-10-25：「画布是画布项目是项目」「主界面最近项目里的画布12
     这些类型应该是未命名工作区，点进去默认应该是画布1」。 */
  const entries = useMemo(() => {
    type Entry = {
      key: string; name: string; canvasId: string; coverKey: string
      updated_at: string; node_count: number; isProject: boolean; workspace?: string
    }
    const groups = new Map<string, CanvasRow[]>()
    const solo: CanvasRow[] = []
    for (const c of canvases) {
      if (c.ws_flag) {
        /* 属于工作区体系 → 归到项目分组。
           ⚠️ workspace 为空的也算（那是**默认工作区**）——
              用户 2026-10-25：「主界面最近项目里的画布12这些类型应该是未命名工作区」。 */
        const ws = (c.workspace || '').trim()
        const arr = groups.get(ws) || []
        arr.push(c)
        groups.set(ws, arr)
      } else {
        solo.push(c)
      }
    }
    const out: Entry[] = []
    for (const [ws, arr] of groups) {
      const wsLabel = ws || '未命名工作区'
      // 项目里的第一张：优先名字正好是「画布 1」的，否则取序号最小/最早创建的
      const first = arr.find((c) => c.name.trim() === '画布 1')
        || arr.slice().sort((a, b) => {
          const na = Number((/^画布\s*(\d+)$/.exec(a.name.trim()) || [])[1] || 0)
          const nb = Number((/^画布\s*(\d+)$/.exec(b.name.trim()) || [])[1] || 0)
          if (na !== nb) return na - nb
          return a.created_at.localeCompare(b.created_at)
        })[0]
      out.push({
        key: `ws:${ws}`, name: wsLabel, canvasId: first.id, coverKey: first.id,
        updated_at: arr.map((c) => c.updated_at).sort().reverse()[0] || '',
        node_count: arr.reduce((s2, c) => s2 + (c.node_count || 0), 0),
        isProject: true, workspace: ws,
      })
    }
    for (const c of solo) {
      out.push({
        key: `cv:${c.id}`, name: c.name, canvasId: c.id, coverKey: c.id,
        updated_at: c.updated_at, node_count: c.node_count || 0, isProject: false,
      })
    }
    return out
  }, [canvases])

  /** 首页「最近项目」：固定按最近更新取 4 个（官方截图就是一行，不带搜索/排序） */
  const rows = useMemo(() => {
    return [...entries]
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
      .slice(0, 4)
  }, [entries])

  /** 全部项目页：受搜索与排序影响 */
  const allRows = useMemo(() => {
    let list = entries.slice()
    const kw = keyword.trim().toLowerCase()
    if (kw) list = list.filter((c) => c.name.toLowerCase().includes(kw))
    list.sort((a, b) => {
      if (sort === 'name') return a.name.localeCompare(b.name, 'zh-CN')
      if (sort === 'nodes') return b.node_count - a.node_count
      return b.updated_at.localeCompare(a.updated_at)
    })
    return list
  }, [entries, keyword, sort])

  /* ⚠️ 日期按 LibTV 真实样式：**`2026-10-18`**（带年份、短横线）。
     原来是 `10/20`（只有月日）—— 对比截图一眼就能看出不像。
     ⚠️ 别用 `toLocaleDateString('zh-CN')`，它给的是 `2026/10/20`（斜杠）。 */
  const fmt = (s: string) => {
    const d = new Date(s)
    if (Number.isNaN(d.getTime())) return ''
    const p2 = (n: number) => String(n).padStart(2, '0')
    return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`
  }

  const NAV = [
    { key: 'home', label: '首页', Icon: Home },
    { key: 'project', label: '项目', Icon: FolderOpen },
    { key: 'asset', label: '资产', Icon: Boxes },
  ]

  /* 桌面端：主进程要关窗 → 这里没有正在编辑的画布，直接回 ack，
     别让关闭干等画布页的保存超时（画布页会自己保存完再 ack）。 */
  useEffect(() => {
    const api = (window as unknown as {
      eliaDesktop?: { win?: { onBeforeClose?: (cb: () => void) => (() => void); ackBeforeClose?: () => void } }
    }).eliaDesktop
    if (!api?.win?.onBeforeClose) return
    return api.win.onBeforeClose(() => { api.win?.ackBeforeClose?.() })
  }, [])

  return (
    <div className="lbv">
      {/* 桌面端：右上角自绘窗口按钮（主界面才有，画布页不显示） */}
      <DesktopWindowBar />
      <aside className="lbv-side">
        <div className="lbv-logo">
          <EliaLogo size={26} />
          <span className="lbv-logo-txt"><span>Elia</span>TV</span>
        </div>

        <nav className="lbv-nav">
          {NAV.map(({ key, label, Icon }) => (
            <button key={key}
                    className={`lbv-nav-item ${nav === key ? 'active' : ''}`}
                    onClick={() => setNav(key)}>
              <Icon size={15} /> {label}
            </button>
          ))}
          <button className="lbv-nav-item"
                  onClick={() => { setSettingsTab('skill'); setSettingsOpen(true) }}>
            <Boxes size={15} /> 插件
            <ChevronRight size={12} className="ml-auto opacity-45" />
          </button>
        </nav>

        <div className="lbv-sec">
          <div className="lbv-sec-title">创作</div>
          <button className="lbv-side-item" onClick={() => create()} title="新建一个无限画布">
            <Globe size={14} /> EliaTV 画布
          </button>
          <button className="lbv-side-item" onClick={() => setNav('agent')}
                  title="EliaTV Agent（Skill 创作台）">
            <Sparkles size={14} /> EliaTV Agent<i className="lbv-badge">BETA</i>
          </button>
        </div>
        {/* ⚠️ 2026-10-21 用户：「将左侧导航的设置调整到最下方」——
           「设置」从「创作」分组里挪出来，单独钉在侧栏最底部
           （.lbv-side-foot 是 margin-top:auto 的底部容器）。 */}
        <div className="lbv-side-foot">
          <button className="lbv-side-item" onClick={() => setSettingsOpen(true)}>
            <SettingsIcon size={14} /> 设置
          </button>
        </div>
      </aside>

      <main className="lbv-main">
        {/* ⚠️ 这里原来有个右上角「设置」胶囊，已删（用户 2026-10-25：「主界面右上角的设置按钮删除」）。
            设置入口仍在**左侧栏最底部**（搜索 setSettingsOpen 的另一处），功能不丢。 */}

        <div className={`lbv-body${nav === 'agent' ? ' lbv-body-flush' : ''}`}>
          {detailFileId && (
            <MediaDetailModal
              fileId={detailFileId}
              onClose={() => setDetailFileId(null)}
              onChanged={reloadAssets}
            />
          )}

          {nav === 'agent' ? (
            /* ── EliaTV Agent（1:1 复刻 LibTV 的 Skill 创作台）── */
            <AgentPage onOpenSettings={() => setSettingsOpen(true)} />
          ) : nav === 'asset' ? (
            /* ── 资产页（1:1 对齐 LibTV：左侧列表 + 右侧统计栏）── */
            <div className="flex min-h-full gap-6">
              <div className="min-w-0 flex-1">
                <div className="mb-3 flex items-center justify-between">
                  <h1 className="text-[15px] font-semibold text-[var(--c-fg)]">生成历史</h1>
                  <span className="cursor-default text-[11.5px] text-[var(--c-fg-5)]">所有评级 ⌄</span>
                </div>
                <div className="mb-5 flex items-center gap-1.5">
                  {([['all', '全部'], ['image', '图片'], ['video', '视频'], ['audio', '音频']] as const).map(([k, label]) => (
                    <button key={k}
                            className={`rounded-full px-3 py-[3px] text-[11.5px] transition ${
                              assetType === k
                                ? 'bg-[var(--c-fg)] text-[var(--c-bg)]'
                                : 'text-[var(--c-fg-4)] hover:bg-[var(--c-hover)] hover:text-[var(--c-fg)]'
                            }`}
                            onClick={() => setAssetType(k)}>
                      {label} <span className="opacity-60">{assetCounts[k]}</span>
                    </button>
                  ))}
                </div>
                {assetGroups.map(([date, items]) => (
                  <section key={date} className="mb-7">
                    <div className="mb-3 text-[12px] text-[var(--c-fg-3)]">{date}</div>
                    <div className="flex flex-wrap gap-4">
                      {items.map((f) => (
                        <button key={f.id}
                                className="group relative h-[84px] w-[84px] overflow-hidden rounded-lg border border-[var(--c-border)] bg-[var(--c-surface-2)] transition hover:border-[var(--c-border-strong)]"
                                title={f.name}
                                onClick={() => setDetailFileId(f.id)}>
                          {f.kind === 'image' ? (
                            /* 文件损坏/已被清理时隐藏，不显示浏览器那个破碎图标 */
                            <img src={fileRaw(f.id)} alt={f.name} loading="lazy"
                                 className="h-full w-full object-cover"
                                 onError={(e) => { (e.currentTarget as HTMLImageElement).style.visibility = 'hidden' }} />
                          ) : f.kind === 'video' ? (
                            <span className="flex h-full w-full items-center justify-center text-[var(--c-fg-4)]">
                              <Film size={20} />
                            </span>
                          ) : (
                            <span className="flex h-full w-full items-center justify-center text-[var(--c-fg-4)]">
                              <Music size={20} />
                            </span>
                          )}
                        </button>
                      ))}
                    </div>
                  </section>
                ))}
                {assetGroups.length === 0 && (
                  <div className="py-24 text-center text-[12px] text-[var(--c-fg-5)]">没有更多了</div>
                )}
              </div>
              {/* 右侧统计栏（原版就是这三行） */}
              <aside className="w-[180px] shrink-0 border-l border-[var(--c-border)] pl-4">
                <div className="space-y-1 pt-1">
                  <div className="flex items-center gap-2 rounded-md bg-[var(--c-hover)] px-2 py-1.5 text-[11.5px] text-[var(--c-fg)]">
                    <Clock size={13} /> 生成历史
                    <span className="ml-auto text-[var(--c-fg-5)]">{assetCounts.all}</span>
                  </div>
                  <div className="flex items-center gap-2 px-2 py-1.5 text-[11.5px] text-[var(--c-fg-4)]">
                    <FolderOpen size={13} /> 个人资产库
                    <span className="ml-auto text-[var(--c-fg-5)]">0</span>
                  </div>
                  <div className="flex items-center gap-2 px-2 py-1.5 text-[11.5px] text-[var(--c-fg-4)]">
                    <Link2 size={13} /> 可灵资产库
                    <span className="ml-auto text-[var(--c-fg-5)]">0</span>
                  </div>
                </div>
              </aside>
            </div>
          ) : nav === 'project' ? (
            /* ── 全部项目页（LibTV 点「项目」/「查看全部」进来都是这一页）── */
            <>
              <div className="lbv-proj-head">
                <button className="lbv-back" onClick={() => setNav('home')}>
                  <ChevronRight size={13} className="rotate-180" /> 返回
                </button>
                <h1>全部项目</h1>
                <div className="ml-auto flex items-center gap-2">
                  <div className="lbv-search">
                    <input value={keyword} onChange={(e) => setKeyword(e.target.value)}
                           placeholder="搜索项目" />
                    <Search size={12} />
                  </div>
                  <select className="lbv-sort" value={sort}
                          onChange={(e) => setSort(e.target.value as any)}>
                    <option value="updated">最近更新</option>
                    <option value="name">按名称</option>
                    <option value="nodes">按节点数</option>
                  </select>
                </div>
              </div>

              <div className="lbv-proj-grid">
                {/* 首格：创建新视频项目 */}
                <button className="lbv-proj-card is-create" onClick={() => create()}>
                  <span className="lbv-proj-cover">
                    <span className="lbv-proj-plus"><Plus size={20} /></span>
                  </span>
                  <b>创建新的视频项目</b>
                </button>
                {allRows.map((c) => (
                  <div key={c.key} className="lbv-proj-card group"
                       onClick={() => (window.location.hash = `#/c/${c.canvasId}`)}>
                    <span className="lbv-proj-cover">
                      {covers[c.coverKey]
                        ? <img src={fileRaw(covers[c.coverKey])} alt="" />
                        : <ImageIcon size={26} className="opacity-30" />}
                    </span>
                    <b>{c.name}</b>
                    <i>{fmt(c.updated_at)}</i>
                    <span className="lbv-proj-ops">
                      <button title={c.isProject ? '重命名项目' : '重命名'} onClick={(e) => rename(c, e)}><Pencil size={12} /></button>
                      <button className="danger" title="删除" onClick={(e) => remove(c, e)}>
                        <Trash2 size={12} />
                      </button>
                    </span>
                  </div>
                ))}
              </div>
              {canvases.length === 0 && (
                <div className="lbv-empty">还没有项目，点左上「创建新的视频项目」开始</div>
              )}
            </>
          ) : (
            <>
          <div className="lbv-create">
            <button className="lbv-create-btn" onClick={() => create()} disabled={creating}>
              {/* 点阵底 + 两层"涟漪"（错开 2s）—— 让点阵像往外扩散一样动起来。
                  ⚠️ 必须在按钮内部且 pointer-events:none，否则会盖住点击。 */}
              <span className="lbv-dot-base" aria-hidden />
              <span className="lbv-dot-flow" aria-hidden />
              <span className="lbv-dot-flow is-delay" aria-hidden />
              <span className="lbv-create-plus"><Plus size={24} /></span>
              <span className="lbv-create-label">新建画布创作</span>
            </button>

            {/* ⚠️ 快捷入口（用户 2026-10-20 给的截图）：
                 五个按钮排在「新建画布」**下方**，点一下直接建画布 + 预置对应节点。
                 「智能剪辑」保留原行为（只建空画布，进剪辑工作流）。 */}
            <div className="lbv-quick-row">
              {QUICK_STARTS.map(({ key, label, Icon }) => (
                <button key={key} className="lbv-quick" onClick={() => quickStart(key)}
                        disabled={creating} title={`新建${label}画布`}>
                  <span className="lbv-quick-ico"><Icon size={20} strokeWidth={1.7} /></span>
                  <span className="lbv-quick-label">{label}</span>
                </button>
              ))}
            </div>
          </div>

          <section className="lbv-sec-block">
            <div className="lbv-sec-head">
              <h2>最近项目</h2>
              <div className="ml-auto flex items-center gap-2">
                {/* 搜索/排序只在「全部项目」页有；首页这块只留「查看全部」 */}
                <button className="lbv-link" onClick={() => setNav('project')}>
                  查看全部 <ChevronRight size={12} />
                </button>
              </div>
            </div>

            {rows.length === 0 ? (
              <div className="lbv-projects">
                <button className="lbv-pcard lbv-pcard-new" onClick={() => create()}>
                  <span className="lbv-pcard-thumb"><span className="lbv-pcard-ph"><Plus size={26} /></span></span>
                  <span className="lbv-pcard-info">
                    <b>创建第一个画布</b>
                    <i>让灵感有一个开始的地方</i>
                  </span>
                </button>
              </div>
            ) : (
              <div className="lbv-projects">
                {rows.map((c) => (
                  <div key={c.key} className="lbv-pcard group"
                       onClick={() => (window.location.hash = `#/c/${c.canvasId}`)}>
                    <span className="lbv-pcard-thumb">
                      {/* ⚠️ 有封面 → 直接铺满（object-fit:cover）；
                          没有 → 图标装在一个**小方形磁贴**里
                          （LibTV 就是这样：缩略区是横的，图标磁贴是方的）。 */}
                      {covers[c.coverKey]
                        ? <img src={fileRaw(covers[c.coverKey])} alt="" />
                        : <span className="lbv-pcard-ph"><Share2 size={20} strokeWidth={1.7} /></span>}
                    </span>
                    <span className="lbv-pcard-info">
                      <b>{c.name}</b>
                      <i>{fmt(c.updated_at)}</i>
                    </span>
                    {/* hover 才浮出的进入箭头（对齐 BeefTV 首页卡片） */}
                    <ArrowRight className="lbv-pcard-arrow" />
                    <span className="lbv-pcard-ops">
                      <button title={c.isProject ? '重命名项目' : '重命名'} onClick={(e) => rename(c, e)}>
                        <Pencil size={12} />
                      </button>
                      <button className="danger" title="删除" onClick={(e) => remove(c, e)}>
                        <Trash2 size={12} />
                      </button>
                    </span>
                  </div>
                ))}
              </div>
            )}
          </section>
            </>
          )}
        </div>
      </main>

      {/* 删除确认弹窗（替代原生 confirm）。挂在最外层、portal 到 body，
          不受主界面任何 overflow/transform 影响。 */}
      {askConfirm.dialog()}
    </div>
  )
}