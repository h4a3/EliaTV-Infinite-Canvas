import { create } from 'zustand'

export type ThemeName = 'light' | 'dark' | 'system' | 'libtv' | 'oii'

const THEME_KEY = 'ic-theme'

/** 把主题写到 <html data-theme="...">，CSS 变量随之切换 */
export function applyTheme(t: ThemeName): void {
  document.documentElement.dataset.theme = t
}

/** 系统当前偏好（Windows 深色模式会返回 dark） */
export function systemTheme(): 'light' | 'dark' {
  try {
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

/** 把用户选择（含 system）解析成实际生效的具体主题
 *  libtv 是第三套独立配色（不走 light/dark），直接原样返回 */
export function resolveTheme(t: ThemeName): 'light' | 'dark' | 'libtv' | 'oii' {
  return t === 'system' ? systemTheme() : t
}

/** 启动时读取上次选择的主题（默认跟随系统） */
export function initialTheme(): ThemeName {
  try {
    const v = localStorage.getItem(THEME_KEY)
    return v === 'dark' || v === 'light' || v === 'system' || v === 'libtv' || v === 'oii' ? v : 'system'
  } catch {
    return 'system'
  }
}

// ---------- 画布操作方案 ----------
// classic：左键拖拽平移画布，Shift+左键框选（本项目一直以来的习惯，**默认**）
// libtv  ：左键拖拽框选节点，空格/中键拖拽平移（LibTV 风格）
//
// 可回滚设计（任一通道都能退回默认）：
//   ① 设置 →「画布操作」点「经典（默认）」      ← 正常路径
//   ② 地址栏加 ?canvas=classic                 ← UI 操作不了时的逃生口
//   ③ 控制台 localStorage.removeItem('ic-canvas-mode')  ← 最后手段
//   ④ git revert 本次提交                        ← 代码级回退
export type CanvasMode = 'classic' | 'libtv' | 'oiioii'

const CANVAS_MODE_KEY = 'ic-canvas-mode'

/** 读取画布操作方案：URL 参数 > 本地存储 > 默认 classic */
export function initialCanvasMode(): CanvasMode {
  try {
    const fromUrl = new URLSearchParams(window.location.search).get('canvas')
    if (fromUrl === 'classic' || fromUrl === 'libtv') return fromUrl
  } catch { /* ignore */ }
  try {
    return localStorage.getItem(CANVAS_MODE_KEY) === 'libtv' ? 'libtv' : 'classic'
  } catch {
    return 'classic'
  }
}

export interface Settings {
  hub: { base_url: string }
  deepseek: { skill_path: string }
  /** ⚠️ 用户 2026-10-21：视频生成「自动核对参数」开关（默认关）。
   *  开启后，豆包发来参数确认清单时应用**自动发确认消息**，不用用户点按钮。
   *  ⚠️ 自动发消息会被豆包判人机验证、账号风控（历史踩坑）→ 默认关闭。 */
  video?: { auto_confirm_params?: boolean }
}

// ---------- 视频生成模型（按能力从高到低：2.5 → 2.0 → 2.0 Fast → 2.0 Mini）----------
/* 视频模型：只保留**后端已支持**的通道（豆包 Seedance系列）。
   LibTV 列表里还有 Wan 3.0 / Minimax H3 / 2.0 VIP 等，本项目 hub 未接，
   加进来点了会走 provider 校验失败 —— 所以不展示。*/
export const VIDEO_MODELS: {
  value: string; label: string; secs?: string; vip?: boolean; desc?: string
}[] = [
  { value: 'seedance_v2.5', label: 'Seedance 2.5', secs: '2min' },
  { value: 'seedance_v2.0_std', label: 'Seedance 2.0', secs: '2min' },
  { value: 'seedance_v2.0', label: 'Seedance 2.0 Fast', secs: '1min' },
  { value: 'seedance_v2.0_mini', label: 'Seedance 2.0 Mini', secs: '30s' },
]

const VIDEO_MODEL_KEY = 'ic-video-model'
// 外接模型列表缓存（由 CustomModels 写入，供展示名解析用）
export const CUSTOM_MODELS_CACHE_KEY = 'ic-custom-models'

/* ── 外接模型（custom:<id>）→ 显示名 ──────────────────────────────────
   ⚠️⚠️ 用户 2026-10-21：「点击外接模型后模型参数会显示成乱码」——
      底栏那颗胶囊直接打出 `custom:18dadbb00c63`（原始 id），完全没法看。
      原因：图片节点用的是 `IMAGE_MODELS.find(...)?.label || imgModel`，
      内置表里当然没有外接模型 → 直接把 id 当名字显示。
   ✅ 统一走这里：先查内存里的外接模型列表，再查 localStorage 缓存，
      最后才退回 id（仍比 `custom:xxx` 好看）。
      缓存由 `ensureCustomModelsCache()` 在启动时拉一次 `/api/custom-models` 写入，
      所以**不打开设置面板也能显示正确名字**。 */

/** 读取本地缓存的外接模型列表 */
function cachedCustomModels(): { id: string; name?: string; model?: string }[] {
  try {
    const raw = localStorage.getItem(CUSTOM_MODELS_CACHE_KEY)
    if (!raw) return []
    const arr = JSON.parse(raw)
    return Array.isArray(arr) ? arr : []
  } catch {
    return []
  }
}

/** 外接模型 `custom:<id>` → 显示名 */
export function customModelLabel(
  v?: string,
  list?: { id: string; name?: string; model?: string }[],
): string {
  if (!v) return ''
  if (!v.startsWith('custom:')) return v
  const id = v.slice('custom:'.length)
  const hit = (list || []).find((x) => x.id === id)
  if (hit) return hit.name || hit.model || v
  const m = cachedCustomModels().find((x) => x.id === id)
  if (m) return m.name || m.model || v
  return id
}

let _cacheFetched = false
/** 启动时拉一次外接模型列表写进 localStorage（保证各处都能显示正确名字）。 */
export function ensureCustomModelsCache(): void {
  if (_cacheFetched) return
  _cacheFetched = true
  const run = async () => {
    try {
      const { api } = await import('./api')
      const r: any = await api.get('/api/custom-models')
      const list = r?.models || []
      if (list.length) {
        // ⚠️ 只缓存**展示需要的字段**（id/name/model/kind）——
        //   模型对象里还有 base_url、api_key 等字段，没必要落盘。
        localStorage.setItem(CUSTOM_MODELS_CACHE_KEY, JSON.stringify(
          list.map((m: any) => ({ id: m.id, name: m.name, model: m.model, kind: m.kind })),
        ))
      }
    } catch { /* ignore */ }
  }
  void run()
}

/** 生图模型 value → 展示名（外接模型 `custom:<id>` 走自定义模型表） */
export function imgModelLabel(v?: string, list?: { id: string; name?: string; model?: string }[]): string {
  if (!v) return ''
  const hit = IMAGE_MODELS.find((m) => m.value === v)
  if (hit) return hit.label
  return customModelLabel(v, list)
}

/** 模型 value → 卡片下方展示名（对齐 LibTV：显示实际使用的模型，如「豆包 Seedance 2.5」） */
export function videoModelLabel(v?: string, list?: { id: string; name?: string; model?: string }[]): string {
  switch (v) {
    case 'seedance_v2.5': return 'Seedance 2.5'
    case 'seedance_v2.0_std': return 'Seedance 2.0'
    case 'seedance_v2.0_mini': return 'Seedance 2.0 Mini'
    case 'seedance_v2.0': return 'Seedance 2.0 Fast'
    default:
      // ⚠️ 外接模型：原来返回 '' → 胶囊是**空白**；现在显示它在设置里配的名字
      if (v && v.startsWith('custom:')) return customModelLabel(v, list)
      return v || ''
  }
}

// ---------- 生图模型（豆包 Seedream 系列；后端原样透传给豆包）----------
/* 生图模型（字段对齐 LibTV 的模型选择器：名称 / 说明 / 预计耗时 / 图标）
   - desc  选中项下方那句说明（LibTV：准确生成与编辑，复杂指令稳定还原）
   - secs  右侧耗时徽章（LibTV：30s / 20s）
   - icon  左侧图标 key：spark=星形 / wand=魔杖 / cube=立方 / bars=柱状 / eye=眼 / bolt=闪电 */
export interface ImageModel {
  value: string; label: string; short?: string
  desc?: string; secs?: string; icon?: 'spark' | 'wand' | 'cube' | 'bars' | 'eye' | 'bolt' | 'gpt' | 'video'
}
export const IMAGE_MODELS: ImageModel[] = [
  { value: 'doubao-seedream-5-0-lite', label: 'Seedream 5.0 Lite', short: '5.0 Lite',
    desc: '快速出图，日常创作够用', secs: '12s', icon: 'spark' },
  { value: 'doubao-seedream-4-5-251128', label: 'Seedream 4.5', short: '4.5',
    desc: '质量与速度均衡', secs: '20s', icon: 'wand' },
  { value: 'doubao-seedream-4-0-250828', label: 'Seedream 4.0', short: '4.0',
    desc: '构图稳定，适合分镜草图', secs: '30s', icon: 'cube' },
  { value: 'doubao-seedream-3-0-t2i-2409', label: 'Seedream 3.0', short: '3.0',
    desc: '老模型，仅供兼容', secs: '40s', icon: 'bars' },
]

const IMAGE_MODEL_KEY = 'ic-image-model'

// ---------- 生图风格（对标豆包；后端无独立参数，这里作为提示词前缀注入）----------
export interface ImageStyle { value: string; label: string; hint: string }

export const IMAGE_STYLES: ImageStyle[] = [
  // ↓ 前 7 项沿用豆包生图界面出现过的风格命名（据公开资料交叉核对，豆包未公开官方清单）
  { value: '', label: '无风格', hint: '' },
  { value: 'portrait', label: '人像摄影', hint: '照片级真实感、自然光影、细腻肤质' },
  { value: 'guofeng', label: '国风丹青', hint: '工笔重彩、绢本设色、传统中国画意境' },
  { value: 'anime', label: '二次元动漫', hint: '日式赛璐璐动画、干净线稿、明快上色' },
  { value: 'film', label: '复古胶片', hint: '胶片颗粒、复古色调、轻微漏光与暗角' },
  { value: 'art', label: '艺术', hint: '油画质感、笔触明显、画廊级艺术感' },
  { value: '3d', label: '3D', hint: '三维渲染、柔和全局光照、真实材质细节' },
  // ↓ 以下为本项目补充的扩展风格（豆包界面未见过同名项）
  { value: 'ink', label: '水墨国风', hint: '中国水墨画、山水意境、宣纸质感与留白' },
  { value: 'cyber', label: '赛博朋克', hint: '霓虹光效、未来都市、冷暖对比强烈' },
  { value: 'clay', label: '黏土定格', hint: '黏土软陶质感、圆润造型、微缩景深' },
  { value: 'pixel', label: '像素复古', hint: '像素艺术、有限色板、复古游戏画面' },
  { value: 'minimal', label: '极简线条', hint: '极简线稿、低饱和、大面积留白' },
]

const IMAGE_STYLE_KEY = 'ic-image-style'

export interface DoubaoAccount {
  id: string
  nickname: string
  status: string
  quota_used: number
  quota_limit: number
  cooldown_reason?: string
}

export interface DeepseekAccount {
  id: string
  name: string
  status: string
  busy?: boolean
}

interface AppState {
  theme: ThemeName
  setTheme: (t: ThemeName) => void
  canvasMode: CanvasMode
  setCanvasMode: (m: CanvasMode) => void
  videoModel: string
  setVideoModel: (v: string) => void
  imageModel: string
  setImageModel: (v: string) => void
  /** 下面三个与 BeefTV 的「默认模型」对齐（文本 / 助手 / 音频）：
   *  文本 = 文本节点里生成提示词用的对话模型；助手 = AI 对话栏的模型；
   *  音频 = 音频节点的默认音色模型。空串 = 未设置（各节点自己回落推荐值）。 */
  textModel: string
  setTextModel: (v: string) => void
  assistantModel: string
  setAssistantModel: (v: string) => void
  audioModel: string
  setAudioModel: (v: string) => void
  settingsOpen: boolean
  setSettingsOpen: (v: boolean) => void
  /** 打开设置时**指定落在哪个标签**（如左栏「插件」→ 'skill'）。
   *  null = 用默认页签。SettingsModal 消费一次后置回 null。 */
  settingsTab: string | null
  setSettingsTab: (v: string | null) => void
  sidebarOpen: boolean
  setSidebarOpen: (v: boolean) => void
  settings: Settings | null
  loadSettings: () => Promise<void>
  saveSettings: (key: string, value: Record<string, unknown>) => Promise<void>
}

/** 默认视频模型：设置页可改，新建视频节点的初值（默认 Seedance 2.0 Fast） */
function initialVideoModel(): string {
  try { return localStorage.getItem(VIDEO_MODEL_KEY) || 'seedance_v2.0' } catch { return 'seedance_v2.0' }
}

/** 默认生图模型：设置页可改，新建图片节点的初值（默认 Seedream 5.0 Lite） */
function initialImageModel(): string {
  try { return localStorage.getItem(IMAGE_MODEL_KEY) || IMAGE_MODELS[0].value } catch { return IMAGE_MODELS[0].value }
}

/** 文本 / 助手 / 音频默认模型：没设置就返回空串，由各节点自己回落推荐值 */
const TEXT_MODEL_KEY = 'ic-text-model'
const ASSISTANT_MODEL_KEY = 'ic-assistant-model'
const AUDIO_MODEL_KEY = 'ic-audio-model'

function initialModel(key: string): string {
  try { return localStorage.getItem(key) || '' } catch { return '' }
}

export const useApp = create<AppState>((set, get) => ({
  theme: initialTheme(),
  setTheme: (t) => {
    try { localStorage.setItem(THEME_KEY, t) } catch { /* ignore */ }
    applyTheme(resolveTheme(t))
    set({ theme: t })
  },
  canvasMode: initialCanvasMode(),
  setCanvasMode: (m) => {
    try { localStorage.setItem(CANVAS_MODE_KEY, m) } catch { /* ignore */ }
    set({ canvasMode: m })
  },
  videoModel: initialVideoModel(),
  setVideoModel: (v) => {
    try { localStorage.setItem(VIDEO_MODEL_KEY, v) } catch { /* ignore */ }
    set({ videoModel: v })
  },
  imageModel: initialImageModel(),
  setImageModel: (v) => {
    try { localStorage.setItem(IMAGE_MODEL_KEY, v) } catch { /* ignore */ }
    set({ imageModel: v })
  },
  textModel: initialModel(TEXT_MODEL_KEY),
  setTextModel: (v) => {
    try { localStorage.setItem(TEXT_MODEL_KEY, v) } catch { /* ignore */ }
    set({ textModel: v })
  },
  assistantModel: initialModel(ASSISTANT_MODEL_KEY),
  setAssistantModel: (v) => {
    try { localStorage.setItem(ASSISTANT_MODEL_KEY, v) } catch { /* ignore */ }
    set({ assistantModel: v })
  },
  audioModel: initialModel(AUDIO_MODEL_KEY),
  setAudioModel: (v) => {
    try { localStorage.setItem(AUDIO_MODEL_KEY, v) } catch { /* ignore */ }
    set({ audioModel: v })
  },
  settingsOpen: false,
  setSettingsOpen: (v) => set({ settingsOpen: v }),
  settingsTab: null,
  setSettingsTab: (v) => set({ settingsTab: v }),
  /* AI 对话栏默认**关闭**：只有点底部 Dock 上那个气泡按钮才会打开。
     打开后 Dock 按钮会「起飞」消失，面板的收起按钮把它送回 Dock；没有关闭按钮。 */
  sidebarOpen: false,
  setSidebarOpen: (v) => set({ sidebarOpen: v }),
  settings: null,
  loadSettings: async () => {
    const s = await (await fetch('/api/settings')).json()
    set({ settings: s })
  },
  saveSettings: async (key, value) => {
    await fetch(`/api/settings/${key}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ value }),
    })
    await get().loadSettings()
  },
}))
