// 设置弹窗：视频 API key / hub 地址 / DeepSeek skill 路径 / 豆包账号管理
import { useEffect, useRef, useState } from 'react'
import { Check, Loader2, MonitorSmartphone, QrCode, RefreshCw, RotateCcw, Sun, Moon, Tags, Trash2, X } from 'lucide-react'
import { api } from '../api'
import AccountPool from './AccountPool'
import CustomModels from './CustomModels'
import { useConfirm } from '../useConfirm'
import SelfCheck from './SelfCheck'
import { useApp, IMAGE_MODELS, VIDEO_MODELS, type CanvasMode } from '../store'

interface HubAccount {
  id: string; nickname: string; status: string
  quota_used: number; quota_limit: number
  quota_remaining?: number
  cooldown_reason?: string; logged_in?: boolean; available?: boolean
}

interface DSAccount {
  id: string; name: string; status: string; busy?: boolean
}

type Tab = 'overview' | 'appearance' | 'models' | 'skill'

interface WorkflowStatus {
  workbench: { name: string; frontend_ready: boolean }
  doubao: { online: boolean; managed: boolean; accounts: number; available_accounts: number }
  deepseek: { accounts: number; wasm_ready: boolean; skill_ready: boolean }
}

interface UnifiedAccount {
  type: 'doubao' | 'deepseek'
  id: string
  name: string
  status: string
  quota_remaining?: number
  quota_limit?: number
}

export default function SettingsModal() {
  /* ⚠️ **Dock 栏位置**（用户 2026-10-22：设置里可调 dock 位置，支持左/右/下/上）。
     设置面板是独立组件 → 改完写 localStorage + 派发 `dock-pos:set` 事件给 Editor。 */
  const [dockPos, setDockPosState] = useState<'bottom' | 'top' | 'left' | 'right'>(() => {
    try {
      const v = localStorage.getItem('cv.dockPos')
      return (v === 'top' || v === 'left' || v === 'right') ? v : 'bottom'
    } catch { return 'bottom' }
  })
  const setDockPos = (k: 'bottom' | 'top' | 'left' | 'right') => {
    setDockPosState(k)
    try { localStorage.setItem('cv.dockPos', k) } catch { /* 忽略 */ }
    window.dispatchEvent(new CustomEvent('dock-pos:set', { detail: k }))
  }

  const askConfirm = useConfirm()
  const open = useApp((s) => s.settingsOpen)
  const setOpen = useApp((s) => s.setSettingsOpen)
  const theme = useApp((s) => s.theme)
  const setTheme = useApp((s) => s.setTheme)
  // 界面风格（第一级）：default = Windows 配色（浅/深），libtv = LibTV 深色配色
  const [styleKind, setStyleKind] = useState<'default' | 'libtv' | 'oii'>(
    () => (localStorage.getItem('ui-style') as 'default' | 'libtv' | 'oii') || 'default',
  )
  // 切风格时立刻把配色也切到该风格下的代表值，避免停留在另一个风格的配色上
  useEffect(() => {
    try { localStorage.setItem('ui-style', styleKind) } catch { /* ignore */ }
    if (styleKind === 'libtv') setTheme('libtv')
    else if (styleKind === 'oii') setTheme('oii')
    else if (theme === 'libtv' || theme === 'oii') setTheme('system')
  }, [styleKind])
  const canvasMode = useApp((s) => s.canvasMode)
  const setCanvasMode = useApp((s) => s.setCanvasMode)
  const videoModel = useApp((s) => s.videoModel)
  const setVideoModel = useApp((s) => s.setVideoModel)
  const imageModel = useApp((s) => s.imageModel)
  const setImageModel = useApp((s) => s.setImageModel)
  const { settings, loadSettings, saveSettings } = useApp()
  /* ── 桌面端（Electron）：关闭窗口时的行为 ──────────────────────
     用户 2026-10-25：「关闭的时候提示最小化或者直接关闭，可以在设置设置」
     ask  = 每次弹窗问；tray = 直接最小化到托盘；quit = 直接退出
     存后端 settings（desktop.close_behavior），主进程关闭时读它。 */
  const [closeBehavior, setCloseBehaviorState] = useState<'ask' | 'tray' | 'quit'>('ask')
  const isDesktop = !!(window as unknown as { eliaDesktop?: { isDesktop?: boolean } }).eliaDesktop?.isDesktop

  useEffect(() => {
    const v = (settings as unknown as { desktop?: { close_behavior?: string } })?.desktop?.close_behavior
    if (v === 'ask' || v === 'tray' || v === 'quit') setCloseBehaviorState(v)
  }, [settings])

  const setCloseBehavior = (v: 'ask' | 'tray' | 'quit') => {
    setCloseBehaviorState(v)
    void saveSettings('desktop', { close_behavior: v })
    // 立刻让主进程生效（不必等下次启动）
    try {
      (window as unknown as { eliaDesktop?: { win?: { setCloseBehavior?: (x: string) => void } } })
        .eliaDesktop?.win?.setCloseBehavior?.(v)
    } catch { /* ignore */ }
  }

  /* ⚠️ 用户 2026-10-21：视频生成「自动核对参数」开关（默认关） */
  const [autoConfirmParams, setAutoConfirmParams] = useState(false)
  const [tab, setTab] = useState<Tab>('models')   // 默认落在「模型与账号」：打开即见账号状态
  const [tabInited, setTabInited] = useState(false)
  // 外部指定的落地页签（左栏「插件」→ 'skill'）；消费一次后清空
  const wantTab = useApp((s) => s.settingsTab)
  const setWantTab = useApp((s) => s.setSettingsTab)

  /* ⚠️ 打开设置时若指定了页签就跳过去（用户 2026-10-25：
     「点击插件直接弹到设置的插件 skill 页面」）。
     只在 open 由 false→true 的那一下生效 —— 否则用户在设置里手动切页签，
     会被这个 effect 一直拽回去。 */
  const prevOpenRef = useRef(false)
  useEffect(() => {
    if (open && !prevOpenRef.current) {
      if (wantTab) {
        setTab(wantTab as Tab)
        setWantTab(null)      // 消费掉，避免下次打开又被拽到同一页
      }
      setTabInited(true)
    }
    prevOpenRef.current = open
  }, [open, wantTab, setWantTab])

  // hub 地址
  const [hubUrl, setHubUrl] = useState('')
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)

  // DeepSeek 设置
  const [skills, setSkills] = useState<{ name: string; path: string; enabled: boolean }[]>([])
  // 内置 Skill 库（随项目附带，开箱即用）
  /* ⚠️ Skill 目录**由后端给**（`settings.deepseek.skills_dir`），前端不写死盘符。
     写死的话仓库一换目录/换盘符，Skill 注入就静默找不到文件（2026-10-25 改名时发现）。 */
  const skillPathOf = (file: string) => {
    const dir = (settings as any)?.deepseek?.skills_dir || ''
    return dir ? `${dir.replace(/[\\/]+$/, '')}/${file}` : file
  }
  const BUILTIN: { name: string; file: string; desc: string; star: number; def?: boolean }[] = [
    { name: 'Seedance 2.0 导演（默认）', file: 'seedance-2.0-director.md', star: 0, def: true,
      desc: '即梦 Seedance 2.0 官方提示词规范：@引用语法、运镜复刻、特效模仿、视频延长/编辑、音乐卡点、电商广告、短剧、科普。新建时默认启用。' },
    { name: '长安 AI 漫剧技能集', file: 'changan-ai-drama-suite.md', star: 0,
      desc: 'E:////AllSkill 里 25 个长安漫剧技能合并版：导演总控 / 编剧 / 剧本分析 / 角色六维设定图 / 场景俯视·四视图·VR / 分镜九宫格 / 即梦防穿帮规范 / H3 三段提示词 / 拉片与穿帮修复。' },
    { name: 'LibTV 制作铁律', file: 'libtv-production.md', star: 0,
      desc: '提示词六段结构 + 7 条铁律：质感词锁死、定版图作锚、角色比例 6.5 头身、零文字零数字、负面词不点名（反召唤）、时长≤12s、以人为主体。底层 Seedance 2.0。' },
    { name: 'MiniMax H3 官方格式', file: 'minimax-h3-official.md', star: 0,
      desc: 'H3 官方三字段结构（integrated_multimodal_description / overall_soundscape / non_diegetic_music）+ 时间戳镜头 + 说话人标签 + 参考素材分工。4-15s，音画同帧生成，无独立负面词字段。' },
    { name: '小说 → 竖屏漫剧/短剧 全管线', file: 'novel-to-manga-drama.md', star: 3500,
      desc: '大纲→角色→美术→剧本→分镜 五阶段全流程。硬指标：段≤15s、切 2-5s、关键帧钉 0.00s 与各切点、集时长按阅读速度估算、前 3 节拍必须冷开场钩子。' },
  ]
  const [newSkillName, setNewSkillName] = useState('')
  const [skillMsg, setSkillMsg] = useState('')      // 去重/错误提示
  const [newSkillPath, setNewSkillPath] = useState('')
  const [skillExists, setSkillExists] = useState<boolean | null>(null)

  // 豆包账号
  const [hubAccounts, setHubAccounts] = useState<HubAccount[]>([])
  const [hubOnline, setHubOnline] = useState(true)
  const [hubErr, setHubErr] = useState('')
  const [qrWaiting, setQrWaiting] = useState(false)
  const [qrHint, setQrHint] = useState('')
  const [qrDataUrl, setQrDataUrl] = useState('')
  const [nicksBusy, setNicksBusy] = useState(false)
  const [workflow, setWorkflow] = useState<WorkflowStatus | null>(null)
  const [unifiedAccounts, setUnifiedAccounts] = useState<UnifiedAccount[]>([])

  useEffect(() => { if (open) loadSettings() }, [open])
  useEffect(() => {
    if (!open) return
    api.get('/api/workflow/status').then(setWorkflow).catch(() => setWorkflow(null))
    api.get('/api/workflow/accounts').then((r) => setUnifiedAccounts(r.accounts || [])).catch(() => setUnifiedAccounts([]))
  }, [open])
  useEffect(() => {
    if (!settings || !open) return
    setHubUrl(settings.hub?.base_url || 'http://127.0.0.1:8100/hub')
    const cfg: any = settings.deepseek
    const list = Array.isArray(cfg?.skills) ? cfg.skills : []
    // 首次使用：默认启用 Seedance 2.0 导演规范
    if (!list.length) {
      const seedancePath = skillPathOf('seedance-2.0-director.md')
      setSkills([{ name: 'Seedance 2.0 导演（默认）', path: seedancePath, enabled: true }])
      saveSettings('deepseek', {
        skills: [{ name: 'Seedance 2.0 导演（默认）', path: seedancePath, enabled: true }],
        skill_path: seedancePath,
      })
      return
    }
    setSkills(list)
    /* 「自动核对参数」开关初值（默认关） */
    setAutoConfirmParams(!!settings.video?.auto_confirm_params)
  }, [settings, open])

  // 豆包账号加载 + 扫码轮询
  // hub 已合并进本进程（同一 8100 端口），连不上只能是后端自身异常，
  // 所以把错误原文留下来显示，而不是提示「去启动另一个脚本」。
  const loadHub = () => api.get('/api/hub/state').then((r) => {
    const accs = (r.accounts || []).slice().sort((a: HubAccount, b: HubAccount) =>
      a.id.localeCompare(b.id, undefined, { numeric: true }))
    setHubAccounts(accs)
    setHubOnline(true)
    setHubErr('')
  }).catch((e) => { setHubOnline(false); setHubErr((e as Error)?.message || String(e)) })

  useEffect(() => {
    if (open && tab === 'models') loadHub()
  }, [open, tab])


  // 扫码期间轮询状态，并直接生成二维码图片
  useEffect(() => {
    if (!qrWaiting) return
    const t = setInterval(async () => {
      try {
        const s = await api.get('/api/hub/accounts/qr/status')
        const q = s.qr || s || {}
        if (q.qr_base64) {
          // qr_base64 本身就是 PNG 图片的 base64，直接显示
          setQrDataUrl(`data:image/png;base64,${q.qr_base64}`)
          setQrHint('请用豆包 App 扫描下方二维码')
        }
        // ⚠️ 用户 2026-11-17 「扫码了但卡死反复扫码」：多数情况是扫完**没在手机上点确认**。
        //   这里把「必须点确认」说到最显眼，避免用户以为扫一下就完了。
        if (q.status === 'scanned') setQrHint('✅ 已扫码 —— 请到手机上点「确认登录」（不点会一直等待，约 5 分钟后过期）')
        else if (q.status === 'confirmed' || q.status === 'success' || q.done) {
          setQrWaiting(false); setQrDataUrl(''); setQrHint('登录成功'); loadHub()
        } else if (q.status === 'expired' || q.status === 'cancelled') {
          setQrWaiting(false); setQrDataUrl(''); setQrHint('二维码已过期，请重新获取')
        }
        loadHub()
      } catch { /* hub 掉线 */ }
    }, 2500)
    return () => clearInterval(t)
  }, [qrWaiting])

  if (!open) return null

  const saveHub = async () => {
    setSaving(true); setSaved(false)
    try {
      await saveSettings('hub', { base_url: hubUrl })
      setSaved(true)
      setTimeout(() => setSaved(false), 2000)
    } finally { setSaving(false) }
  }

  const saveSkills = () => saveSettings('deepseek', { skills, skill_path: skills[0]?.path || '' })
  /** 只取文件名比较，避免 \ 与 / 差异导致「已添加」判断失效 */
  const fileNameOf = (p: string) => (p || '').replace(/\\/g, '/').split('/').pop() || ''
  const hasSkillFile = (file: string, list = skills) => list.some((x) => fileNameOf(x.path) === file)

  const addSkill = () => {
    const p = newSkillPath.trim()
    if (!p) return
    // 防重复：同一文件只允许存在一条
    if (hasSkillFile(fileNameOf(p))) { setSkillMsg(`「${fileNameOf(p)}」已在列表中`); return }
    setSkills((list) => [...list, { name: newSkillName.trim() || p.split(/[\\/]/).pop() || 'Skill', path: p, enabled: true }])
    setNewSkillName(''); setNewSkillPath(''); setSkillMsg('已添加')
  }
  const checkSkills = async () => {
    const enabled = skills.filter((x) => x.enabled)
    if (!enabled.length) { setSkillExists(null); return }
    const r: any = await api.get('/api/deepseek/skill').catch(() => null)
    const list: any[] = r?.skills || []
    const missing = enabled.filter((x) => list.find((y) => y.path === x.path && !y.exists))
    if (missing.length) {
      setSkillExists(false)
      setSaved(false)
      alert('以下 Skill 文件不存在：\n' + missing.map((x) => x.path).join('\n'))
    } else {
      setSkillExists(true)
    }
  }

  const startQR = async () => {
    try {
      // 昵称不再让用户手填：登录成功后 hub 会自动识别豆包账号昵称并回填
      await api.post('/api/hub/accounts/qr/start')
      setQrWaiting(true); setQrDataUrl(''); setQrHint('二维码生成中，请稍候…')
    } catch (e) { setQrHint(`启动失败：${(e as Error).message}`) }
  }

  /** 从本机已登录的豆包客户端 / 浏览器直接导入账号（免扫码）。
   *
   *  用户 2026-11-17：「添加多同步桌面端的豆包账号，和工作版豆包的账号，自动识别路径」。
   *  后端 `local_import.py` 会自动探测本机的豆包普通版 / 工作版客户端、Chrome/Edge 等，
   *  解密其中的 cookie 转成账号；**同一个豆包账号只保留一个**（不会重复添加）。
   */
  const [importing, setImporting] = useState(false)
  const importLocal = async () => {
    setImporting(true)
    try {
      const s = await api.get('/api/hub/accounts/local-sources')
      if (s && s.ok === false) { setQrHint(`扫描失败：${s.error || '未知原因'}`); return }
      const sources = (s?.sources) || []
      const usable = sources.filter((x: { logged_in?: boolean }) => x.logged_in)
      if (!usable.length) {
        const hints = sources
          .map((x: { name: string; error?: string }) => `${x.name}：${x.error || '未登录豆包'}`)
          .join('\n')
        setQrHint(`没找到已登录豆包的本机客户端。\n${hints || '（没扫描到任何豆包客户端或浏览器）'}`)
        return
      }
      const r = await api.post('/api/hub/accounts/import-local', {})
      const results = (r?.results) || []
      const added = results.filter((x: { ok: boolean; updated?: boolean; skipped?: boolean }) => x.ok && !x.updated && !x.skipped).length
      const refreshed = results.filter((x: { ok: boolean; updated?: boolean }) => x.ok && x.updated).length
      const failed = results.filter((x: { ok: boolean }) => !x.ok)
      setQrHint(
        `导入完成：新增 ${added} 个账号${refreshed ? `，刷新 ${refreshed} 个已有账号的登录态` : ''}` +
        (failed.length ? `\n未导入 ${failed.length} 个：${failed.map((x: { name: string; error?: string }) => `${x.name}（${x.error}）`).join('；')}` : '')
      )
      loadHub()
    } catch (e) {
      setQrHint(`导入失败：${(e as Error).message}`)
    } finally {
      setImporting(false)
    }
  }

  /** 重新读取所有已登录账号的昵称（豆包接口只在浏览器上下文可用，每个约十几秒） */
  const refreshNicks = async () => {
    setNicksBusy(true)
    try {
      const r = await api.post('/api/hub/accounts/refresh-nicknames')
      setQrHint(r?.updated ? `已同步 ${r.updated} 个账号昵称` : '没有可同步的账号（需先登录）')
      await loadHub()
    } catch (e) {
      setQrHint(`同步昵称失败：${(e as Error).message}`)
    }
    setNicksBusy(false)
  }

  const toggleAcc = async (id: string) => {
    await api.post(`/api/hub/accounts/${id}/toggle`).catch(() => {})
    loadHub()
  }
  const delAcc = (id: string) => askConfirm.confirm({
    title: '删除账号',
    message: `确定要删除豆包账号「${id}」吗？该账号的登录会话会一并删除，且无法恢复。`,
    onOk: async () => {
      await api.del(`/api/hub/accounts/${id}`).catch(() => {})
      loadHub()
    },
  })

  const statusText = (a: HubAccount) => {
    if (a.cooldown_reason) return `冷却中：${a.cooldown_reason}`
    if (a.status === 'disabled') return '已停用'
    if (a.status === 'active' || a.logged_in) return '可用'
    return a.status
  }
  const totalUsed = hubAccounts.reduce((s, a) => s + (a.quota_used || 0), 0)
  const totalLimit = hubAccounts.reduce((s, a) => s + (a.quota_limit || 0), 0)
  const totalRemaining = hubAccounts.reduce((s, a) => s + (a.quota_remaining ?? ((a.quota_limit || 0) - (a.quota_used || 0))), 0)
  const exhaustedAccounts = hubAccounts.filter((a) => a.logged_in && (a.quota_remaining ?? ((a.quota_limit || 0) - (a.quota_used || 0))) <= 0)

  const field = 'w-full px-3 py-2 text-[13px]'
  const label = 'mb-1.5 block text-[12px] text-[var(--c-fg-3)]'

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--c-overlay)] p-6 backdrop-blur-sm"
         onClick={() => setOpen(false)}>
      <div className="flex h-[760px] max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-[var(--c-border)] bg-[var(--c-surface)] shadow-2xl"
           onClick={(e) => e.stopPropagation()}>
        {/* 头部 */}
        <div className="flex items-center border-b border-[var(--c-border)] px-5 py-3.5">
          <h2 className="text-[15px] font-medium">设置</h2>
          <button className="node-toolbar-btn ml-auto" onClick={() => setOpen(false)}><X size={16} /></button>
        </div>

        <div className="flex min-h-0 flex-1">
          {/* 左侧标签 */}
          <div className="w-40 shrink-0 space-y-0.5 border-r border-[var(--c-border)] p-2.5">
            {([['models', '模型与账号'], ['overview', '工作流总览'], ['appearance', '外观与操作'], ['skill', 'Skill']] as [Tab, string][]).map(([k, l]) => (
              <button key={k} onClick={() => setTab(k)}
                      className={`w-full rounded-lg px-3 py-2 text-left text-[13px] transition ${
                        tab === k ? 'bg-[var(--c-hover)] text-[var(--c-fg)]' : 'text-[var(--c-fg-4)] hover:text-[var(--c-fg-2)]'}`}>
                {l}
              </button>
            ))}
          </div>

          {/* 右侧内容 */}
          <div className="min-w-0 flex-1 overflow-y-auto p-5">
            {tab === 'overview' && (
              <div className="space-y-4">
                <h3 className="text-[14px] font-medium text-[var(--c-fg)]">EliaTV · AI 无限画布工作台</h3>
                {!workflow ? (
                  <p className="text-[12px] text-[var(--c-fg-4)]">正在读取工作流状态…</p>
                ) : (
                  <>
                    <div className="rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] p-4">
                      <div className="text-[13px] font-medium text-[var(--c-accent-text)]">画布工作台</div>
                      <div className="mt-1 text-[11.5px] text-[var(--c-fg-3)]">
                        {workflow.workbench.name}
                        {workflow.workbench.frontend_ready ? ' · 前端已构建' : ' · 前端未构建'}
                      </div>
                    </div>
                    <div className="rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] p-4">
                      <div className="text-[13px] font-medium text-[var(--c-accent-text)]">豆包工作流</div>
                      <div className="mt-1 text-[11.5px] text-[var(--c-fg-3)]">
                        {workflow.doubao.online ? `在线 · 账号 ${workflow.doubao.accounts} 个 · 可用 ${workflow.doubao.available_accounts} 个` : '离线（后端会自动拉起）'}
                        {workflow.doubao.managed ? ' · 由工作台托管' : ''}
                      </div>
                    </div>
                    <div className="rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] p-4">
                      {/* ⚠️ 2026-10-21：DeepSeek 网页端（DS++ 本地账号 / PoW wasm）已删除，
                          这里只说明 API 接入的状态。 */}
                      <div className="text-[13px] font-medium text-[var(--c-ok)]">DeepSeek（API 接入）</div>
                      <div className="mt-1 text-[11.5px] text-[var(--c-fg-3)]">
                        走官方 API 或「外接模型」里的对话模型 · Skill {workflow.deepseek.skill_ready ? '✓' : '✗'}
                      </div>
                    </div>
                  </>
                )}
                {unifiedAccounts.length > 0 && (
                  <div className="rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] p-4">
                    <div className="mb-2 text-[13px] font-medium text-[var(--c-fg)]">统一账号中心</div>
                    <div className="space-y-1.5">
                      {unifiedAccounts.map((a) => (
                        <div key={`${a.type}-${a.id}`} className="flex items-center justify-between text-[11.5px]">
                          <span className="text-[var(--c-fg-2)]">
                            {a.type === 'doubao' ? '豆包' : 'DeepSeek'} · {a.name}（{a.id}）
                          </span>
                          <span className={a.status === 'active' ? 'text-[var(--c-ok)]' : 'text-[var(--c-fg-4)]'}>
                            {a.status === 'active' ? '可用' : a.status}
                            {a.type === 'doubao' && a.quota_remaining !== undefined ? ` · 余 ${a.quota_remaining}/${a.quota_limit}` : ''}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
            {tab === 'appearance' && isDesktop && (
              <div className="space-y-5">
                <div>
                  <h3 className="text-[14px] font-medium text-[var(--c-fg)]">关闭窗口时</h3>
                  <p className="mt-1 text-[11.5px] leading-5 text-[var(--c-fg-4)]">
                    点右上角的关闭按钮（或按 Alt+F4）时的行为。选「每次询问」的话，
                    关闭时会弹窗让你选「最小化到托盘」还是「直接退出」。
                  </p>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  {([['ask', '每次询问'], ['tray', '最小化到托盘'], ['quit', '直接退出']] as const).map(([k, label]) => (
                    <button key={k} onClick={() => setCloseBehavior(k)}
                            className={`rounded-lg border px-3 py-2 text-[12.5px] transition ${
                              closeBehavior === k
                                ? 'border-[var(--c-accent)] bg-[var(--c-info-bg)] text-[var(--c-accent-text)]'
                                : 'border-[var(--c-border)] bg-[var(--c-surface)] text-[var(--c-fg-2)] hover:border-[var(--c-border-strong)]'
                            }`}>
                      {label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {tab === 'appearance' && (
              <div className="space-y-5">
                <div>
                  <h3 className="text-[14px] font-medium text-[var(--c-fg)]">界面风格</h3>
                  <p className="mt-1 text-[11.5px] leading-5 text-[var(--c-fg-4)]">
                    两套配色均取自 Windows 11 系统默认（强调色 <code>#0078D4</code>）。选择后立即生效，并记在本机。
                  </p>
                </div>

                {/* ── 界面风格（第一级）── */}
                <div className="grid grid-cols-3 gap-3">
                  {/* 默认风格 */}
                  <button
                    onClick={() => setStyleKind('default')}
                    className={`rounded-xl border p-3 text-left transition ${
                      styleKind === 'default'
                        ? 'border-[var(--c-accent)] bg-[var(--c-info-bg)]'
                        : 'border-[var(--c-border-strong)] hover:border-[var(--c-border-hover)]'
                    }`}
                  >
                    <div className="mb-2 flex items-center gap-2">
                      <span className="text-[13px] text-[var(--c-fg)]">默认风格</span>
                      {styleKind === 'default' && <Check size={14} className="ml-auto text-[var(--c-accent)]" />}
                    </div>
                    <div className="grid grid-cols-2 gap-1.5">
                      <div className="space-y-1 rounded-md p-1.5" style={{ background: '#f3f3f3' }}>
                        <div className="h-2 w-full rounded" style={{ background: '#ffffff', boxShadow: 'inset 0 0 0 1px #d6d6d6' }} />
                        <div className="h-2 w-2/3 rounded" style={{ background: '#0078d4' }} />
                      </div>
                      <div className="space-y-1 rounded-md p-1.5" style={{ background: '#202020' }}>
                        <div className="h-2 w-full rounded" style={{ background: '#2b2b2b', boxShadow: 'inset 0 0 0 1px #3a3a3a' }} />
                        <div className="h-2 w-2/3 rounded" style={{ background: '#4cc2ff' }} />
                      </div>
                    </div>
                    <p className="mt-1.5 text-[10.5px] leading-4 text-[var(--c-fg-5)]">浅色 + 深色两套</p>
                  </button>

                  {/* LibTV 风格 */}
                  <button
                    onClick={() => setStyleKind('libtv')}
                    className={`rounded-xl border p-3 text-left transition ${
                      styleKind === 'libtv'
                        ? 'border-[var(--c-accent)] bg-[var(--c-info-bg)]'
                        : 'border-[var(--c-border-strong)] hover:border-[var(--c-border-hover)]'
                    }`}
                  >
                    <div className="mb-2 flex items-center gap-2">
                      <span className="text-[13px] text-[var(--c-fg)]">EliaTV 经典</span>
                      {styleKind === 'libtv' && <Check size={14} className="ml-auto text-[var(--c-accent)]" />}
                    </div>
                    <div className="space-y-1.5 rounded-lg p-2.5" style={{ background: '#1a1a1a' }}>
                      <div className="h-2.5 w-full rounded" style={{ background: '#262626', boxShadow: 'inset 0 0 0 1px #2c2c2c' }} />
                      <div className="h-2.5 w-2/3 rounded" style={{ background: '#13d5ff' }} />
                      <div className="h-2.5 w-1/2 rounded" style={{ background: '#b8b8b8' }} />
                    </div>
                    <p className="mt-1.5 text-[10.5px] leading-4 text-[var(--c-fg-5)]">深色（官方令牌）</p>
                  </button>

                  {/* OII 风格 */}
                  <button
                    onClick={() => setStyleKind('oii')}
                    className={`rounded-xl border p-3 text-left transition ${
                      styleKind === 'oii'
                        ? 'border-[var(--c-accent)] bg-[var(--c-info-bg)]'
                        : 'border-[var(--c-border-strong)] hover:border-[var(--c-border-hover)]'
                    }`}
                  >
                    <div className="mb-2 flex items-center gap-2">
                      <span className="text-[13px] text-[var(--c-fg)]">OII 风格</span>
                      {styleKind === 'oii' && <Check size={14} className="ml-auto text-[var(--c-accent)]" />}
                    </div>
                    <div className="space-y-1.5 rounded-lg p-2.5" style={{ background: '#000000' }}>
                      <div className="h-2.5 w-full rounded" style={{ background: '#141414', boxShadow: 'inset 0 0 0 1px #212121' }} />
                      <div className="h-2.5 w-2/3 rounded" style={{ background: '#e6139f' }} />
                      <div className="h-2.5 w-1/2 rounded" style={{ background: '#c4c4c4' }} />
                    </div>
                    <p className="mt-1.5 text-[10.5px] leading-4 text-[var(--c-fg-5)]">纯黑 + 品红</p>
                  </button>
                </div>

                {/* ── 明暗（第二级，仅默认风格有）── */}
                {styleKind === 'default' && (
                  <div className="flex items-center gap-2">
                    <span className="text-[12px] text-[var(--c-fg-3)]">明暗</span>
                    {([['system', '跟随系统', MonitorSmartphone], ['light', '浅色', Sun], ['dark', '深色', Moon]] as const).map(([k, label, Icon]) => (
                      <button
                        key={k}
                        onClick={() => setTheme(k)}
                        className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[12px] transition ${
                          theme === k
                            ? 'border-[var(--c-accent)] bg-[var(--c-info-bg)] text-[var(--c-accent-text)]'
                            : 'border-[var(--c-border)] text-[var(--c-fg-3)] hover:border-[var(--c-border-strong)]'
                        }`}
                      >
                        <Icon size={13} />
                        {label}
                        {theme === k && <Check size={12} />}
                      </button>
                    ))}
                  </div>
                )}

                <p className="text-[11px] leading-5 text-[var(--c-fg-5)]">
                  默认风格 = Windows 11 配色（强调色 <code>#0078D4</code>），支持浅色与深色，可跟随系统自动切换。
                  LibTV 风格 = 深色，取自 LibTV 官方 CSS 令牌（<code>--nt-bg-canvas</code> <code>#1a1a1a</code>、卡片 <code>#262626</code>、品牌色 <code>#13d5ff</code>）。
                  OII 风格 = 纯黑画布 <code>#000000</code> + 面板 <code>#111111</code> + 品红强调 <code>#e6139f</code>（截图颜色聚类实测）。
                  三套风格共用同一套外观语言（圆角 / 边框 / 阴影）。画布点阵、缩略图、连线会一起切换。
                </p>
              </div>
            )}

            {tab === 'appearance' && (
              <div className="space-y-4 border-t border-[var(--c-border)] pt-4">
                <p className="text-[11.5px] leading-5 text-[var(--c-fg-4)]">
                  选择画布上鼠标的操作方式。<strong className="font-medium text-[var(--c-fg-2)]">切换立即生效、不需要重启</strong>，随时可以切回来。
                </p>

                {/* ⚠️ **Dock 栏位置**（用户 2026-10-22：设置里可调 dock 位置，支持左/右/下/上）。 */}
                <div className="pt-1">
                  <div className="mb-2 text-[13px] font-medium text-[var(--c-fg-2)]">Dock 栏位置</div>
                  <div className="grid grid-cols-4 gap-2">
                    {([['bottom', '底部'], ['top', '顶部'], ['left', '左侧'], ['right', '右侧']] as const).map(([k, label]) => (
                      <button key={k} onClick={() => setDockPos(k)}
                              className={`rounded-lg border px-3 py-2 text-[12.5px] transition ${
                                dockPos === k
                                  ? 'border-[var(--c-accent)] bg-[var(--c-info-bg)] text-[var(--c-accent-text)]'
                                  : 'border-[var(--c-border)] bg-[var(--c-surface)] text-[var(--c-fg-2)] hover:border-[var(--c-border-strong)]'
                              }`}>
                        {label}
                      </button>
                    ))}
                  </div>
                  <p className="mt-2 text-[11.5px] leading-5 text-[var(--c-fg-4)]">
                    Dock 栏（添加节点 / 快捷键 / 使用说明等）停靠在画布的哪一边。
                    <strong className="font-medium text-[var(--c-fg-2)]">切换立即生效</strong>，弹出的面板方向会跟着调整。
                  </p>
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  {([
                    ['classic', '经典画布操作', '本项目一直以来的默认方式', [
                      '左键拖动空白 = 平移画布',
                      'Shift + 左键拖动 = 框选节点',
                      '滚轮 = 缩放',
                    ]],
                    ['libtv', 'LibTV 风格操作', '对齐 liblib.tv 画布的操作习惯', [
                      '左键拖动空白 = 框选节点',
                      '空格 + 左键拖动 = 平移画布',
                      '中键拖动 = 平移画布',
                      '滚轮 = 缩放',
                    ]],
                    ['oiioii', 'OiiOii 风格操作', '对齐 oiioii.tv 的画布手感（手势与默认一致）', [
                      '双击左键 = 打开添加节点菜单',
                      '左键拖动空白 = 平移画布',
                      'Shift + 左键拖动 = 框选节点',
                      '滚轮 = 缩放',
                      '点空白 = 收起已展开的 Agent 对话框',
                    ]],
                  ] as [CanvasMode, string, string, string[]][]).map(([k, title, sub, lines]) => (
                    <button
                      key={k}
                      onClick={() => setCanvasMode(k)}
                      className={`rounded-xl border p-4 text-left transition ${
                        canvasMode === k
                          ? 'border-[var(--c-accent)] bg-[var(--c-info-bg)]'
                          : 'border-[var(--c-border)] bg-[var(--c-surface)] hover:border-[var(--c-border-strong)]'
                      }`}
                    >
                      <div className="flex items-center gap-2">
                        <span className="text-[13px] font-medium text-[var(--c-fg)]">{title}</span>
                        {canvasMode === k && <Check size={14} className="text-[var(--c-accent)]" />}
                      </div>
                      <div className="mt-1 text-[11px] text-[var(--c-fg-5)]">{sub}</div>
                      <ul className="mt-2.5 space-y-1">
                        {lines.map((line) => (
                          <li key={line} className="flex gap-1.5 text-[11.5px] text-[var(--c-fg-3)]">
                            <span className="text-[var(--c-accent)]">·</span>
                            <span>{line}</span>
                          </li>
                        ))}
                      </ul>
                    </button>
                  ))}
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <button className="btn" onClick={() => setCanvasMode('classic')} disabled={canvasMode === 'classic'}>
                    <RotateCcw size={14} /> 恢复默认（经典）
                  </button>
                  <span className="text-[11px] text-[var(--c-fg-5)]">
                    当前：{canvasMode === 'libtv' ? 'LibTV 风格' : '经典'}
                  </span>
                </div>

                <div className="rounded-lg bg-[var(--c-info-bg)] px-3 py-2.5 text-[11px] leading-5 text-[var(--c-accent-text)]">
                  <div className="mb-1 font-medium">用起来不对劲时的三条退路</div>
                  ① 在这里点「恢复默认（经典）」<br />
                  ② 地址栏加 <code>?canvas=classic</code> 后回车（UI 点不动时用）<br />
                  ③ 控制台执行 <code>localStorage.removeItem('ic-canvas-mode')</code> 然后刷新<br />
                  <span className="text-[var(--c-fg-4)]">
                    另外这次改动是独立提交的，代码层面也可以整批退回（git revert）。
                  </span>
                </div>
              </div>
            )}

            {tab === 'models' && (
              /* 三块渠道 + 默认模型 + 配置检查。
                 分层语义对齐 BeefTV（它把来源分成 官方算力渠道 / 个人渠道 / 本地渠道）：
                   ① 免费模型 & 本地部署   —— BeefTV 的「本地模型渠道」+ 免费额度
                   ② API 导入的模型        —— BeefTV 的「个人渠道」
                   ③ 豆包模型              —— BeefTV 的「官方算力渠道（BeefAPI）」
                 ⚠️ 顺序是用户定的：先让他把「能白嫖的」配好，再谈买 Key 的，
                    最后才是要扫码登录的豆包。*/
              <div className="space-y-6">
                {/* ── ① 免费模型 & 本地部署 ── */}
                <section className="space-y-3">
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium text-[var(--c-fg)]">免费模型 &amp; 本地部署</div>
                    <div className="mt-0.5 text-[11px] text-[var(--c-fg-5)]">
                      免费额度网关与跑在本机的服务（Ollama / LM Studio / vLLM），不花钱。
                      免费额度会变，失效了换一个或填自己的 Key。
                    </div>
                  </div>
                  <CustomModels only="free-local" />
                </section>

                {/* ── ② API 导入的模型 ── */}
                <section className="space-y-3">
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium text-[var(--c-fg)]">API 导入的模型</div>
                    <div className="mt-0.5 text-[11px] text-[var(--c-fg-5)]">
                      自己买的 API Key（官方或中转）。密钥只存在本地工作区，不写进画布与任务。
                    </div>
                  </div>
                  <CustomModels only="api" />
                </section>

                {/* ── 视频生成：自动核对参数（用户 2026-10-21）── */}
                <section className="space-y-2.5">
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium text-[var(--c-fg)]">视频生成</div>
                    <div className="mt-0.5 text-[11px] text-[var(--c-fg-5)]">
                      带参考图提交时，豆包会先发一段「视频生成参数确认」让你核对。
                    </div>
                  </div>
                  <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border
                                    border-[var(--c-border-strong)] p-3 transition
                                    hover:border-[var(--c-border-hover)]">
                    <input
                      type="checkbox"
                      role="checkbox"
                      checked={autoConfirmParams}
                      onChange={(e) => {
                        const v = e.target.checked
                        setAutoConfirmParams(v)
                        void saveSettings('video', { auto_confirm_params: v })
                      }}
                      className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--c-accent)]" />
                    <span className="min-w-0">
                      <span className="block text-[12.5px] text-[var(--c-fg)]">自动核对参数</span>
                      <span className="mt-1 block text-[11px] leading-5 text-[var(--c-fg-5)]">
                        开启后，豆包发来参数确认清单时应用会**自动回复确认**并开始生成，
                        不用你手动点「核对参数并提交」。
                        <span className="text-[var(--c-warn)]">
                          ⚠️ 自动发消息可能被豆包判定为机器人操作，存在账号风控风险，建议保持关闭。
                        </span>
                      </span>
                    </span>
                  </label>
                </section>

                {/* ── ③ 豆包模型 ── */}
                <section className="space-y-3">
                  <div className="flex items-start gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="text-[13px] font-medium text-[var(--c-fg)]">豆包模型</div>
                      <div className="mt-0.5 text-[11px] text-[var(--c-fg-5)]">
                        一键扫码即可用，无需填 Base URL / API Key。内置 Seedream 生图与 Seedance 生视频。
                      </div>
                    </div>
                    <span className={`shrink-0 rounded-md px-2 py-0.5 text-[10.5px] ${
                      hubOnline ? 'bg-[var(--c-ok-bg)] text-[var(--c-ok)]'
                                : 'bg-[var(--c-warn-bg)] text-[var(--c-warn)]'}`}>
                      {hubOnline ? '已连接' : '未连接'}
                    </span>
                  </div>

                  {!hubOnline && (
                    <div className="rounded-lg bg-[var(--c-warn-bg)] px-3 py-2.5 text-[12px] text-[var(--c-warn)]">
                      豆包 hub 已合并进本工作台（同一进程 · 8100 端口），无需另启脚本。
                      {hubErr && <> 后端错误原文：<code>{hubErr}</code></>}
                    </div>
                  )}
                  <div className="flex flex-wrap items-center gap-2">
                    <button className="btn" onClick={startQR} disabled={qrWaiting || !hubOnline}>
                      {qrWaiting ? <Loader2 size={14} className="animate-spin" /> : <QrCode size={14} />} 扫码添加
                    </button>
                    <button className="btn" onClick={refreshNicks} disabled={nicksBusy || !hubOnline}
                            title="重新读取所有已登录账号的豆包昵称（每个约十几秒）">
                      {nicksBusy ? <Loader2 size={14} className="animate-spin" /> : <Tags size={14} />} 同步昵称
                    </button>
                    <button className="btn" onClick={importLocal} disabled={importing || !hubOnline}
                            title="从本机已登录的豆包客户端（普通版/工作版）或浏览器直接导入账号，不用扫码">
                      {importing ? <Loader2 size={14} className="animate-spin" /> : <MonitorSmartphone size={14} />} 从本机导入
                    </button>
                    <button className="btn" onClick={loadHub} title="刷新"><RefreshCw size={14} /></button>
                  </div>
                  <p className="text-[11px] leading-5 text-[var(--c-fg-5)]">
                    账号昵称无需手填 —— 扫码登录后会自动读取豆包账号的昵称并显示在账号池里。
                  </p>
                  {qrHint && <p className="text-[11.5px] text-[var(--c-fg-4)]">{qrHint}</p>}
                  {qrDataUrl && (
                    <div className="flex justify-center py-2">
                      <img src={qrDataUrl} className="h-56 w-56 rounded-lg border border-[var(--c-border-strong)] bg-white p-2" alt="豆包登录二维码" />
                    </div>
                  )}

                  {/* 账号池面板（视觉与结构移植自 workbuddy2api-panel 的 Web 管理面板） */}
                  <AccountPool onAdd={startQR} />
                </section>

                {/* ⚠️ 2026-10-21 用户要求：「生成模型在设置里取消默认，
                       下次按上次用过的推荐」——
                    原来的「默认模型」网格已移除，对应组件 DefaultModels.tsx
                    已于 2026-10-25 删除（无任何渲染入口，且内部 JSX 里误留了一段块注释
                    会被当文本渲染）。推荐逻辑见 modelUsage.ts：按**最后使用时间**挑。 */}

                {/* ── ⑤ 配置检查（BeefTV 的「问题诊断」）── */}
                <SelfCheck />
              </div>
            )}

            {tab === 'skill' && (
              <div className="space-y-3">
                {/* Skill 管理：这里配置的 Skill 会自动注入所有 DeepSeek 请求（网页端与 API 都生效） */}
                <section className="space-y-2">
                  <h3 className="text-[13px] font-medium text-[var(--c-ok)]">Skill（提示词规范）</h3>
                  <p className="text-[11px] leading-5 text-[var(--c-fg-5)]">
                    在这里添加你自己的 Skill 文件（.md），保存后会<strong className="font-medium text-[var(--c-fg-3)]">自动注入</strong>到所有
                    DeepSeek 请求（文本节点生成分镜提示词、图片反推、脚本拆分镜、对话框），网页端与 API 两种接入方式都生效。
                    <strong className="font-medium text-[var(--c-fg-3)]">一次只能启用一个 Skill</strong>，打开另一个会自动关掉当前的。
                  </p>

                  {skills.length === 0 && (
                    <p className="rounded-lg bg-[var(--c-info-bg)] px-3 py-2 text-[11.5px] text-[var(--c-accent-text)]">
                      还没有配置 Skill，未配置时不会注入任何规范。
                    </p>
                  )}

                  {skills.map((sk, i) => (
                    <div key={i} className="space-y-1.5 rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] p-2.5">
                      <div className="flex items-center gap-2">
                        <input
                          value={sk.name}
                          onChange={(e) => setSkills((l) => l.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))}
                          placeholder="Skill 名称"
                          className="w-40 shrink-0 px-2 py-1 text-[12px]"
                        />
                        <label className="flex items-center gap-1.5 text-[11.5px] text-[var(--c-fg-3)]">
                          <button
                            type="button"
                            /* ⚠️ 这里曾是 role="radio"（**单选**语义）——
                               既然改成可同时开多个，就必须是 checkbox。 */
                            role="checkbox"
                            aria-checked={sk.enabled}
                            /* ⚠️⚠️ 原来这里**互斥单选**（`j === i` 会在开启一个时
                               关掉其余所有）—— 用户 2026-10-20：「skill 可以全部开启」。
                               ✅ 改成**各自独立开关**：点哪个只翻它自己那一个，
                                  其余保持原状，可以同时开多个。 */
                            onClick={() => setSkills((l) => l.map((x, j) => (
                              j === i ? { ...x, enabled: !x.enabled } : x
                            )))}
                            className={`relative h-[18px] w-[32px] shrink-0 rounded-full transition ${
                              sk.enabled ? 'bg-[var(--c-accent)]' : 'bg-[var(--c-border-strong)]'
                            }`}
                            title={sk.enabled ? '点击关闭（本次不注入任何 Skill）' : '启用此 Skill（会关闭其它 Skill）'}
                          >
                            <span className={`absolute top-[2px] h-[14px] w-[14px] rounded-full bg-white transition-all ${
                              sk.enabled ? 'left-[16px]' : 'left-[2px]'
                            }`} />
                          </button>
                          {sk.enabled ? '使用中' : '启用'}
                        </label>
                        <button className="btn ml-auto !px-2.5 !py-1 text-[11px]" onClick={checkSkills}>检查文件</button>
                        <button className="node-toolbar-btn danger" title="删除该 Skill"
                                onClick={() => askConfirm.confirm({
                                  title: '删除 Skill',
                                  message: `确定要删除 Skill「${sk.name || sk.path}」吗？保存后对话将不再注入该规范。`,
                                  onOk: () => setSkills((l) => l.filter((_, j) => j !== i)),
                                })}>
                          <Trash2 size={13} />
                        </button>
                      </div>
                      <input
                        value={sk.path}
                        onChange={(e) => setSkills((l) => l.map((x, j) => (j === i ? { ...x, path: e.target.value } : x)))}
                        placeholder="文件路径，例如 E://DeepSeek Web\seedance2.0skill\zh\SKILL.md"
                        className="w-full px-2 py-1 text-[12px]"
                      />
                    </div>
                  ))}

                  {skillMsg && (
                    <div className="rounded-md bg-[var(--c-info-bg)] px-2 py-1 text-[11.5px] text-[var(--c-accent-text)]">
                      {skillMsg}
                    </div>
                  )}

                  {/* 内置 Skill 库 */}
                  {BUILTIN.length > 0 && (
                    <div className="rounded-xl border border-[var(--c-border)] bg-[var(--c-surface-2)] p-2.5">
                      <div className="mb-1.5 text-[11.5px] font-medium text-[var(--c-fg-2)]">内置 Skill 库</div>
                      <div className="space-y-1.5">
                        {BUILTIN.map((b) => {
                          const added = hasSkillFile(b.file)
                          return (
                            <div key={b.file} className="flex items-center gap-2">
                              <div className="min-w-0 flex-1">
                                <div className="truncate text-[12px] text-[var(--c-fg)]">{b.name}</div>
                                <div className="whitespace-pre-line text-[10.5px] leading-4 text-[var(--c-fg-5)]">
                                  <span className="mr-1.5 rounded bg-[var(--c-info-bg)] px-1 py-px text-[var(--c-accent-text)]">
                                    {b.star === 0 ? '官方 / 对标' : `${b.star >= 1000 ? (b.star / 1000).toFixed(1) + 'k' : b.star}★`}
                                  {b.def && <span className="mr-1.5">· 默认</span>}
                                  </span>
                                  {b.desc}
                                </div>
                              </div>
                              <button
                                className="btn !px-2 !py-1 text-[11px]"
                                disabled={added}
                                onClick={() => setSkills((l) => (hasSkillFile(b.file, l) ? l : [...l, {
                                  name: b.name,
                                  path: skillPathOf(b.file),
                                  enabled: l.length === 0,     // 第一个自动启用，之后需手动开
                                }]))}
                              >
                                {added ? '已添加' : (b.def && skills.length === 0 ? '添加并启用' : '添加')}
                              </button>
                            </div>
                          )
                        })}
                      </div>
                    </div>
                  )}

                  <div className="rounded-xl border border-dashed border-[var(--c-border)] p-2.5">
                    <div className="mb-1.5 text-[11.5px] text-[var(--c-fg-4)]">添加 Skill（自己的 .md 文件）</div>
                    <div className="flex flex-wrap gap-2">
                      <input value={newSkillName} onChange={(e) => setNewSkillName(e.target.value)}
                             placeholder="名称（可空，默认取文件名）" className="min-w-0 flex-1 px-2 py-1 text-[12px]" />
                      <input value={newSkillPath} onChange={(e) => setNewSkillPath(e.target.value)}
                             placeholder="Skill 文件路径（.md）" className="min-w-0 flex-[2] px-2 py-1 text-[12px]" />
                      <button className="btn" onClick={addSkill}>添加</button>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <button className="btn btn-primary" onClick={saveSkills}>保存 Skill 配置</button>
                    {skillExists === true && <span className="text-[12px] text-[var(--c-ok)]">✓ 文件存在</span>}
                    {skillExists === false && <span className="text-[12px] text-[var(--c-danger)]">✗ 文件不存在</span>}
                  </div>
                </section>
                <p className="text-[11.5px] leading-5 text-[var(--c-fg-5)]">
                  每个账号使用独立的浏览器 profile（data/ds_profiles/），登录态长期保留；账号的「记忆」由 DeepSeek 账号自身的云端对话历史承担。
                </p>
              </div>
            )}

          </div>
        </div>
      </div>
      {askConfirm.dialog()}
    </div>
  )
}
