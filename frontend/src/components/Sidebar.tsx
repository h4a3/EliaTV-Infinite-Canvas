// DeepSeek 对话侧边栏（仅 API 接入；网页端 DS++ Cookie 驱动已移除）
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import {
  ArrowUp, ChevronDown, ChevronRight, Clapperboard, Clock, ImageIcon, LayoutGrid,
  Loader2, Minus, PanelRight, PenLine, Plus, Share2, SlidersHorizontal, Sparkles, Trash2, X,
  Brain, Square,
} from 'lucide-react'
import { api } from '../api'
import { useApp } from '../store'
import { CLOSE_MS, DOCK_ICON_SIZE, OPEN_MS, PANEL_CLOSE_TRANSITION, PANEL_OPEN_TRANSITION } from '../dockAnim'
import { streamChat, usageLine, type Usage } from '../chatStream'
import {
  useGenTasks, currentPermission, shouldShowNotifyBar, dismissNotifyBar,
  requestNotifyPermission, elapsedSec, kindLabel, type GenTask,
} from '../genProgress'
import ModelPickerPanel from './ModelPickerPanel'
import SkillPickerPanel, { type SkillPick } from './SkillPickerPanel'
import AttachPickerPanel, {
  LibraryPickerPanel, ChatImageChips, blobToBase64, stripDataPrefix,
  MAX_IMG_BYTES, IMG_ACCEPT, type ChatImage,
} from './AttachPicker'
import { useConfirm } from '../useConfirm'

/** 一次最多带几张图。⚠️ base64 后体积 ×1.34，再叠 history 与 skill 正文，
 *  太多会被网关拒（表现为 413 / 直接断流）。设 6 是「够用且安全」。 */
const MAX_IMG = 6

/** 一条消息。
 *  · `reasoning` —— 深度思考（流式期间一点点长出来）
 *  · `usage`     —— 回答结束后的 token 统计
 *  · `streaming` —— 正在流式输出中（用来显示光标 / 允许「停止」）
 */
interface Msg {
  role: 'user' | 'assistant'
  content: string
  reasoning?: string
  usage?: Usage
  notice?: string
  streaming?: boolean
  /** 用户这一轮附带了几张图。⚠️ 只存**数量**做展示，
   *  图本体不进 messages —— 历史轮次若重传 base64，请求体会迅速撑爆。 */
  images?: number
}
interface DSAccount { id: string; name: string; status: string; busy?: boolean }
interface DSProject { id: string; name: string; chat_id?: string | null }

/**
 * AI 对话栏。
 *
 * 交互模型（对齐 macOS Dock）：
 *   · 只有**底部 Dock 上的气泡按钮**能打开它；打开后那个按钮「起飞」消失。
 *   · 面板上只有一个「收起」按钮，**没有关闭按钮** —— 收起 = 缩回 Dock 上
 *     气泡按钮的位置并消失，按钮再「落回」Dock。面板本身常挂 DOM，所以
 *     输入草稿、正在生成的状态都不会因为收起而丢。
 *
 * 因为要常挂 DOM，`open=false` 时不是卸载而是「缩到 0 + 淡出 + 不吃鼠标事件」。
 */
export default function Sidebar(
  { canvasId, open, onCollapse }:
  { canvasId: string; open: boolean; onCollapse: () => void },
) {
  const [accounts, setAccounts] = useState<DSAccount[]>([])
  const [activeId, setActiveId] = useState('')
  const [messages, setMessages] = useState<Msg[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  /* 当前选中的对话模型（`custom:<id>`）。空 = 还没选，发送时拦下来并打开面板。
     初值取设置页的「默认模型 → 助手模型」；没设就跟随「默认文本模型」
     （与 BeefTV 的「跟随默认文本模型」同一语义）。 */
  const [chatModel, setChatModel] = useState(
    () => useApp.getState().assistantModel || useApp.getState().textModel || '')
  const [modelPanelOpen, setModelPanelOpen] = useState(false)
  /** 「模型选择」按钮：模型面板靠它算位置（面板是 portal 到 body 的，必须由按钮给锚点） */
  const modelRef = useRef<HTMLButtonElement | null>(null)
  /** 当前选中的 Skill（设置里配置的技能规范文件）。选中后以「【Skill：xxx】」写进输入框。 */
  /* ⚠️⚠️ Skill 改成**多选数组**（用户 2026-10-20：「skill 可以全部开启」）：
     原来只能选一个（单对象），要同时用两个规范就必须二选一。
     ✅ 现在 `activeSkills` 是数组：面板里点哪个都往里加（不去重已选的），
        点 ✕ 只摘掉**那一个**，其余不受影响。
     ⚠️ `skillPaths` 本来就是数组（发给后端的白名单），两者必须同步维护 ——
        胶囊显示 activeSkills，实际注入只看 skillPaths。 */
  const [activeSkills, setActiveSkills] = useState<{ name: string; path: string }[]>([])
  /** 这次对话要注入哪些 Skill（文件路径白名单）。
   *  ⚠️ 为什么不在发送时读 activeSkill：那是组件 state，而发送可能发生在
   *    标签被删掉之后 —— 标签删了但白名单还在，模型就会被一条看不见的规范约束。
   *    这份状态跟着 applySkill / removeSkill 同步维护，才是唯一真值。 */
  const [skillPaths, setSkillPaths] = useState<string[]>([])
  /* ⚠️⚠️ 输入区改成 **contenteditable**（用户 2026-10-20：
     「Skill 能随意插入在我输入的文本内容里面」）。
     纯 textarea 做不到 —— 它里面只能有字符，不能有"胶囊"这种元素；
     想插在文字中间就只能用 contenteditable，胶囊是一个 inline-block 的
     `contenteditable=false` 元素，文字可以绕着它排，光标能停在它前后。
     ⚠️ 状态仍是 `input`（纯文本，**不含**胶囊名字）：胶囊走 activeSkills/skillPaths。 */
  const ceRef = useRef<HTMLDivElement | null>(null)
  /** 来自用户**打字**的变更 → 不要回写 DOM（否则光标跳到末尾） */
  const typingRef = useRef(false)
  /* ⚠️⚠️ **必须记住最后一次光标位置**（用户 2026-10-20 报"插到开头去了"）：
     点 Skill 面板的按钮时焦点会离开输入框，`window.getSelection()` 就不在
     输入区里了 → 拿不到光标 → 只能退到"末尾/开头"。
     ✅ 在输入区里打字/点选/失焦前都把 range 存下来，插入时优先用它。 */
  const lastRangeRef = useRef<Range | null>(null)
  const saveCaret = () => {
    const el = ceRef.current
    const sel = window.getSelection()
    if (!el || !sel || !sel.rangeCount) return
    const r = sel.getRangeAt(0)
    if (el.contains(r.startContainer)) lastRangeRef.current = r.cloneRange()
  }

  /** 从 DOM 读出**纯文本**：跳过胶囊节点，<br> 记作换行。 */
  const readCeText = (el: HTMLElement): string => {
    let out = ''
    el.childNodes.forEach((n) => {
      if (n.nodeType === Node.TEXT_NODE) out += n.textContent || ''
      else if (n.nodeType === Node.ELEMENT_NODE) {
        const e = n as HTMLElement
        if (e.hasAttribute('data-chip')) return       // 胶囊不算正文
        if (e.tagName === 'BR') { out += '\n'; return }
        out += readCeText(e)
      }
    })
    return out
  }

  /** 光标放到末尾 */
  const caretToEnd = (el: HTMLElement) => {
    const r = document.createRange()
    r.selectNodeContents(el)
    r.collapse(false)
    const sel = window.getSelection()
    sel?.removeAllRanges()
    sel?.addRange(r)
  }

  /** 造一颗胶囊节点（× 用原生监听，因为这是 DOM 手工建的） */
  const makeChipNode = (sk: { name: string; path: string }) => {
    const chip = document.createElement('span')
    chip.className = 'ds-skill-chip'
    chip.setAttribute('data-chip', sk.path)
    chip.setAttribute('contenteditable', 'false')
    chip.title = `${sk.name}（点 × 移除）`
    const ico = document.createElement('span')
    ico.className = 'ds-chip-ico'
    ico.textContent = '✦'
    const nm = document.createElement('span')
    nm.className = 'ds-chip-name'
    nm.textContent = sk.name
    const x = document.createElement('button')
    x.type = 'button'
    x.className = 'ds-chip-x nodrag nopan'
    x.title = '移除这个 Skill'
    x.textContent = '×'
    x.addEventListener('mousedown', (e) => e.preventDefault())  // 别抢走选区
    x.addEventListener('click', (e) => {
      e.preventDefault(); e.stopPropagation(); removeSkill(sk.path)
    })
    chip.append(ico, nm, x)
    return chip
  }

  /** 把整段内容（胶囊 + 文字）重建到 DOM 里 —— 只在**外部**改 input 时才调 */
  const renderCe = (text: string, skills = activeSkillsRef.current) => {
    const el = ceRef.current
    if (!el) return
    el.innerHTML = ''
    skills.forEach((sk) => {
      el.appendChild(makeChipNode(sk))
      el.appendChild(document.createTextNode(' '))   // 胶囊后留一个空格，接着写更顺
    })
    text.split('\n').forEach((line, i) => {
      if (i) el.appendChild(document.createElement('br'))
      if (line) el.appendChild(document.createTextNode(line))
    })
    caretToEnd(el)
  }

  /** 在**光标处**插入一颗 Skill 胶囊（用户要的"随意插在文本里"） */
  const insertSkillAtCaret = (sk: { name: string; path: string }) => {
    const el = ceRef.current
    if (!el) return
    const sel = window.getSelection()
    let range: Range
    /* 优先级：① 当前选区（还在输入区里）→ ② 保存的最后光标 → ③ 末尾 */
    if (sel && sel.rangeCount && el.contains(sel.getRangeAt(0).startContainer)) {
      range = sel.getRangeAt(0)
    } else if (lastRangeRef.current && el.contains(lastRangeRef.current.startContainer)) {
      range = lastRangeRef.current
    } else {
      range = document.createRange()
      range.selectNodeContents(el)
      range.collapse(false)
    }
    el.focus()
    range.deleteContents()
    const chip = makeChipNode(sk)
    range.insertNode(chip)
    // 胶囊后面补一个空格并让光标落到空格之后
    const sp = document.createTextNode(' ')
    chip.parentNode?.insertBefore(sp, chip.nextSibling)
    const after = document.createRange()
    after.setStart(sp, 1)
    after.collapse(true)
    sel?.removeAllRanges()
    sel?.addRange(after)
    typingRef.current = true
    setInput(readCeText(el))
  }

  /* ⚠️ 这两个 ref 只是为了让 `applySkill` / `removeSkill` 能读到**最新**的 state。
     那两个函数在 onClick 里定义，拿不到还没刷新的闭包值 —— 不加 ref 会
     "点了没反应 / 摘错那一个"。useEffect 每次 state 变就同步一次。 */
  const activeSkillsRef = useRef(activeSkills)
  const activeSkillPathsRef = useRef<string[]>([])
  useEffect(() => { activeSkillsRef.current = activeSkills }, [activeSkills])
  useEffect(() => { activeSkillPathsRef.current = skillPaths }, [skillPaths])
  const [skillPanelOpen, setSkillPanelOpen] = useState(false)
  const skillRef = useRef<HTMLButtonElement | null>(null)

  /* ── 图片附件（用户 2026-10-18：＋ 菜单 → 本地上传 / 素材库添加）────
     ⚠️ 附件的 base64 存在**组件 state**里，发送时才随请求带上。
        这和 Skill 刻意存在模块级不同：附件是**这次消息的临时内容**，
        发完就该清掉，而且面板收起不能让它消失（面板常挂 DOM，state 天然满足）。
        真正需要长期留存的是 Skill（每次对话都要按规范走）。 */
  const [chatImages, setChatImages] = useState<ChatImage[]>([])
  const [attachMenuOpen, setAttachMenuOpen] = useState(false)
  const [libPanelOpen, setLibPanelOpen] = useState(false)
  /** ＋ 菜单与素材库面板共用这个锚点（原先还有个「上传素材」按钮，
   *  功能与 ＋ 菜单重复，已删除）。面板是 portal 到 body 的，必须由按钮给锚点。 */
  const attachRef = useRef<HTMLButtonElement | null>(null)
  const localInputRef = useRef<HTMLInputElement | null>(null)
  const [imgErr, setImgErr] = useState('')

  /** 加入一张附件。上限张数防呆：再多很多模型也不接。 */
  const addImages = (list: ChatImage[]) => {
    setImgErr('')
    setChatImages((old) => {
      const have = new Set(old.map((x) => x.id))
      const next = [...old, ...list.filter((x) => !have.has(x.id))]
      if (next.length > MAX_IMG) {
        setImgErr(`一次最多带 ${MAX_IMG} 张图，已保留前 ${MAX_IMG} 张`)
        return next.slice(0, MAX_IMG)
      }
      return next
    })
  }
  const removeImage = (id: string) =>
    setChatImages((old) => old.filter((x) => x.id !== id))

  /** 本地上传：校验类型/体积 → 读 base64 → 存 blob: URL 供缩略图显示。 */
  const onLocalFiles = async (files: FileList | null) => {
    if (!files || !files.length) return
    setImgErr('')
    const out: ChatImage[] = []
    for (const f of Array.from(files)) {
      if (!f.type.startsWith('image/')) {
        setImgErr(`「${f.name}」不是图片，已跳过`)
        continue
      }
      if (f.size > MAX_IMG_BYTES) {
        setImgErr(`「${f.name}」${(f.size / 1048576).toFixed(1)}MB 超过 ${MAX_IMG_BYTES / 1048576}MB 上限，已跳过`)
        continue
      }
      try {
        const b64 = await blobToBase64(f)
        out.push({
          id: `local:${f.name}:${f.size}:${Date.now()}:${out.length}`,
          name: f.name,
          mime: f.type || 'image/png',
          b64: stripDataPrefix(b64),
          // blob: URL 立即可用于 <img>；不用等上传完再显示
          url: URL.createObjectURL(f),
          fromLibrary: false,
        })
      } catch {
        setImgErr(`读取「${f.name}」失败`)
      }
    }
    if (out.length) addImages(out)
  }

  /* 浏览器通知（用户 2026-10-18：点「开启」要真能用）。
     ⚠️ 原来那条通知条是**纯装饰**：按钮没绑 onClick、✕ 也不生效。
        `requestPermission()` 必须由用户手势直接调用，所以点击处理里
        **第一件事**就是调它，中间不能 await 任何东西。 */
  const [showNotifyBar, setShowNotifyBar] = useState(() => shouldShowNotifyBar())
  const [notifyOn, setNotifyOn] = useState(() => currentPermission() === 'granted')
  const [notifying, setNotifying] = useState(false)

/**
 * 选了 Skill / 创作入口。
 *
 * ⚠️ **Skill 走胶囊、创作入口走文字标签**（用户 2026-10-18）：
 *   · Skill → 只更新 `activeSkill` + `skillPaths`，界面上出现一个胶囊，
 *     点 × 整块删掉。**不要**再往 textarea 里插「【Skill：xxx】」文字 ——
 *     那样胶囊和文字会重复显示，而且纯文字标签删不干净（要逐字退格）。
 *   · 创作入口（爆款预设 / 上传改编 / 批量分镜）不是 Skill、没有文件可注入，
 *     仍然写成「【xxx】」文字标签，让用户能在输入框里看到并修改。
 */
  const applySkill = (p: SkillPick) => {
    if (p.type === 'skill') {
      /* 多选：再点一个就**追加**。
         ✅ 同时同步 activeSkills（渲染胶囊）+ skillPaths（发给后端的白名单）。 */
      if (p.path && activeSkillPathsRef.current.includes(p.path)) return  // 已选过
      setActiveSkills((old) => [...old, { name: p.name, path: p.path }])
      setSkillPaths((old) => (old.includes(p.path) ? old : [...old, p.path]))
      /* ⚠️ 关键：插到**光标处**（用户 2026-10-20「能随意插在我输入的文本内容里面」）。
         不是在开头、也不是在末尾 —— 用户把光标放在哪，胶囊就落在哪。 */
      insertSkillAtCaret({ name: p.name, path: p.path })
      return
    }
    // 创作入口：也是文字标签（与 Skill 同一套语言）
    setActiveSkills([])
    setSkillPaths([])
    setInput((old) => `${old}【${p.label}】 `)
  }

  /** 点某个胶囊上的 ✕ → **只摘掉那一个**（其余 Skill 不受影响）。 */
  const removeSkill = (path: string) => {
    // ① 先删 DOM 里那颗胶囊（连它后面那个空格一起删，免得留双空格）
    const el = ceRef.current
    el?.querySelectorAll('[data-chip]').forEach((n) => {
      if (n.getAttribute('data-chip') === path) {
        const nx = n.nextSibling
        if (nx && nx.nodeType === Node.TEXT_NODE && (nx.textContent || '').startsWith(' ')) {
          nx.textContent = (nx.textContent || '').slice(1)
          if (!nx.textContent) nx.parentNode?.removeChild(nx)
        }
        n.parentNode?.removeChild(n)
      }
    })
    // ② 再同步 state（顺手把正文重新读一遍：删胶囊可能让两段文字贴到一起）
    setActiveSkills((old) => old.filter((s) => s.path !== path))
    setSkillPaths((old) => old.filter((p) => p !== path))
    if (el) { typingRef.current = true; setInput(readCeText(el)) }
  }
  /* ⚠️ 只有**外部**改 input 时才回写 DOM；用户打字时不回写（否则光标跳到末尾）。
     typingRef 在 onInput 里置 true，这个 effect 见到就跳过并复位。 */
  useEffect(() => {
    if (typingRef.current) { typingRef.current = false; return }
    renderCe(input)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [input])

  /** 正在进行的流式请求的取消函数（点「停止」时调它，真的 abort 网络） */
  const cancelRef = useRef<(() => void) | null>(null)
  const [mode] = useState<'expert'>('expert')   // 网页端不再区分专家/识图/快速，统一一种
  // 接入方式：web = 网页端（需登录账号）；api = DeepSeek 官方 API。与设置页同一份配置
  // 网页端（DS++ Cookie 驱动）已移除：DeepSeek 固定走 API 接入
  const [dsMode] = useState<'web' | 'api'>('api')
  const bottomRef = useRef<HTMLDivElement>(null)
  // ---- 浮窗：可拖动 / 可缩放 / 可收起（1:1 对齐 LibTV 截图）----
  // 实测：宽 398.67，按截图比例（浮窗 613×1002）反推高≈652
  const W_KEY = 'ds-panel-w', H_KEY = 'ds-panel-h'
  const POS_KEY = 'ds-panel-pos'
  const readNum = (k: string, def: number, lo: number, hi: number) => {
    const raw = Number(localStorage.getItem(k))
    return Number.isFinite(raw) && raw >= lo && raw <= hi ? raw : def
  }
  /* 「分屏」= 把面板停靠到右边缘、占满高度（用户 2026-11-12：
     「点击分屏可以固定在右侧，类似于实时日志」）。
     停靠态下：贴右边、满高、只留左边把手调宽度、标题栏不再可拖动
     （位置已经由停靠决定，拖动没有意义）。 */
  const DOCKED_KEY = 'ic-ai-docked'
  const [docked, setDocked] = useState(() => {
    try { return localStorage.getItem(DOCKED_KEY) === '1' } catch { return false }
  })
  const toggleDocked = () => setDocked((v) => {
    const n = !v
    try { localStorage.setItem(DOCKED_KEY, n ? '1' : '0') } catch { /* ignore */ }
    return n
  })
  const [panelW, setPanelW] = useState(() => readNum(W_KEY, 398.67, 300, 1200))
  const [panelH, setPanelH] = useState(() => readNum(H_KEY, 652, 240, 1600))
  const [pos, setPos] = useState<{ x: number; y: number }>(() => {
    const raw = localStorage.getItem(POS_KEY)
    if (raw) { try { return JSON.parse(raw) } catch { /* ignore */ } }
    /* ⚠️ dock 放在**右侧**时，面板默认位置（屏幕右侧）会被 dock 盖住
       → 用户报「右侧ai对话框丢失了」（用户 2026-10-22）。
       ✅ 往左让开 dock 那一侧（dock 竖排时占 66px）。 */
    let dockRight = false
    try { dockRight = localStorage.getItem('cv.dockPos') === 'right' } catch { /* 忽略 */ }
    /* ⚠️ dock 在右侧时它占 **24 + 60 = 84px**（dock 本体 60 + 距边缘 24），
       面板默认贴右边 → 会压住 dock（用户 2026-10-22：「ai对话框丢失了」）。
       ✅ 往左让开整个 84px。 */
    return {
      x: Math.max(8, window.innerWidth - 420 - (dockRight ? 84 : 0)),
      y: 72,
    }
  })
  const dragRef = useRef<{
    mode: 'move' | 'n' | 's' | 'e' | 'w' | 'ne' | 'nw' | 'se' | 'sw'
    dx: number; dy: number; w: number; h: number
  } | null>(null)
  const persist = (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* ignore */ } }

  // ── 「从 Dock 图标弹出来 / 缩回 Dock 图标」的动画基准 ────────────────
  // 原点 = Dock 上那个气泡按钮的中心（换算成相对面板左上角的坐标）；
  // 起始缩放 = 按钮高度 / 面板高度 —— 于是 scale 到最小时，整块面板刚好
  // 是按钮那个尺寸、落在按钮的位置上，「面板变成按钮」才成立。
  // 用 useLayoutEffect：open 变化的同一帧就把基准算好，否则第一帧会用
  // 上一次的值闪一下。量的是**包住按钮的 slot** —— 按钮自己在做缩放
  // 动画，直接量它会随动画抖动。
  const [origin, setOrigin] = useState({ x: 0, y: 0 })
  const [minScale, setMinScale] = useState(0.06)
  useLayoutEffect(() => {
    const slot = document.querySelector('[data-ai-dock-slot]') as HTMLElement | null
    if (!slot) return
    const r = slot.getBoundingClientRect()
    setOrigin({ x: r.left + r.width / 2 - pos.x, y: r.top + r.height / 2 - pos.y })
    setMinScale(Math.max(0.02, (r.height || DOCK_ICON_SIZE) / Math.max(1, panelH)))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, pos.x, pos.y, panelH])

  /* 调整把手的方向（用户 2026-11-12：「拖动调整宽度应该四周都可以」）。
     原来只有 'w'（左）和 'h'（底）两个方向，其余三边/四角都拖不动。
     'move' = 拖标题栏整体移动；其余按边/角组合。 */
  const startDrag = (mode: 'move' | 'n' | 's' | 'e' | 'w' | 'ne' | 'nw' | 'se' | 'sw') => (e: React.PointerEvent) => {
    // ⚠️ 标题栏上的按钮必须放行。
    // 下面那句 preventDefault() 会取消 pointerdown，而**取消 pointerdown 之后
    // 浏览器就不再派发 mousedown / mouseup / click 这组「兼容鼠标事件」**
    // （Pointer Events 规范如此）；再加上 setPointerCapture 把事件抢到标题栏，
    // 结果就是标题栏里每个按钮的 onClick 永远不触发 ——
    // 用户看到的就是「点收起毫无反应」。按钮自己处理，标题栏不接管。
    if ((e.target as HTMLElement).closest('button, [data-nodrag]')) return
    dragRef.current = { mode, dx: e.clientX - pos.x, dy: e.clientY - pos.y, w: panelW, h: panelH }
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    e.preventDefault(); e.stopPropagation()
  }
  const onDrag = (e: React.PointerEvent) => {
    const d = dragRef.current
    if (!d) return
    e.preventDefault()
    const M = d.mode
    if (M === 'move') {
      const x = Math.max(0, Math.min(window.innerWidth - d.w, e.clientX - d.dx))
      const y = Math.max(0, Math.min(window.innerHeight - 80, e.clientY - d.dy))
      setPos({ x, y }); persist(POS_KEY, JSON.stringify({ x, y }))
      return
    }
    const MINW = 300, MAXW = 1200, MINH = 240, MAXH = 1600
    const right = pos.x + panelW        // 当前右边缘
    const bottom = pos.y + panelH       // 当前下边缘

    /* ── 宽度：左(w) / 右(e) ──────────────────────────────────────
       拖左边时**右边缘保持不动**（用 right 反算宽度），这样手感是
       "左边跟手、右边钉住"，而不是整个面板跟着平移。
       停靠态贴右边缘 → 右边天然钉住，只处理左把手。 */
    if (M.includes('w')) {
      if (docked) {
        const w = Math.max(MINW, Math.min(MAXW, window.innerWidth - e.clientX))
        setPanelW(w); persist(W_KEY, String(w))
      } else {
        const nx = Math.max(0, Math.min(e.clientX, right - MINW))
        const w = Math.max(MINW, Math.min(MAXW, right - nx))
        setPos((p) => ({ ...p, x: nx })); setPanelW(w)
        persist(POS_KEY, JSON.stringify({ x: nx, y: pos.y }))
        persist(W_KEY, String(w))
      }
    }
    if (M.includes('e') && !docked) {
      const w = Math.max(MINW, Math.min(MAXW, e.clientX - pos.x))
      setPanelW(w); persist(W_KEY, String(w))
    }

    /* ── 高度：上(n) / 下(s)。停靠态是满高，不允许改 ── */
    if (!docked) {
      if (M.includes('n')) {
        const ny = Math.max(0, Math.min(e.clientY, bottom - MINH))
        const h = Math.max(MINH, Math.min(MAXH, bottom - ny))
        setPos((p) => ({ ...p, y: ny })); setPanelH(h)
        persist(POS_KEY, JSON.stringify({ x: pos.x, y: ny }))
        persist(H_KEY, String(h))
      }
      if (M.includes('s')) {
        const h = Math.max(MINH, Math.min(MAXH, e.clientY - pos.y))
        setPanelH(h); persist(H_KEY, String(h))
      }
    }
  }
  const endDrag = (e: React.PointerEvent) => {
    dragRef.current = null
    try { (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId) } catch { /* ignore */ }
  }

  /* ⚠️ 2026-10-21：按用户要求**删除全部 DeepSeek 网页端功能** ——
     网页版账号管理（Playwright 登录）整套没了，这里不再拉账号。
     DeepSeek 现在只走 API（官方 Key，或外接模型里的 custom:<id>）。 */
  const loadAccounts = () => { setAccounts([]) }
  useEffect(() => { loadAccounts() }, [])
  // 登录窗口是异步完成的（扫码后才关窗），这里轮询账号状态，
  // 并监听设置页登录完成的事件，保证 UI 及时变成「已登录」
  useEffect(() => {
    // 「添加到 Chat」：框选工具条把选中节点作为引用塞进输入框（LibTV 同名功能）
    const onAddRefs = (e: any) => {
      const refs: string[] = e?.detail?.refs || []
      if (!refs.length) return
      setInput((old) => (old.trim() ? `${old.trim()}\n${refs.join('\n')}` : refs.join('\n')))
    }
    window.addEventListener('chat:add-references', onAddRefs)
    return () => {
      window.removeEventListener('chat:add-references', onAddRefs)
    }
  }, [])

  // 轮询登录状态（登录窗口进行中时）
  useEffect(() => {
    if (!accounts.some((a) => a.busy)) return
    const t = setTimeout(loadAccounts, 3000)
    return () => clearTimeout(t)
  }, [accounts])

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages])


  const newChat = async () => {
    /* ⚠️ 网页端项目已删除；API 模式下「新对话」= 清空当前上下文 */
    setMessages([])
    setMessages([])
  }

  /**
   * 发送（流式）。
   *
   * 走 `/api/chat/stream` 而不是老的 `/api/deepseek/chat`：
   * 老的是一次性返回，拿不到「深度思考逐字吐出」，也没有 token 统计。
   *
   * ⚠️ 每次都基于**当前 messages 快照**构造 history，不要在回调里读 state ——
   * 回调是异步触发的，那时 state 已经被这条新消息改过了。
   */
  const send = async () => {
    const text = input.trim()
    // 只带图、不带文字时也要能发（用户可能就想让模型看图）
    const imgs = chatImages
    if ((!text && imgs.length === 0) || busy) return
    // 没选模型 → 别发出去挨一句报错，直接把选择面板叫出来
    if (!chatModel) { setModelPanelOpen(true); return }

    // 只把「已经想完、正文有内容」的轮次带进上下文：
    // 正在流式的那条内容还可能是半截，带进去会让模型看到断句。
    const history = messages
      .filter((m) => m.role === 'user' || (m.content && !m.streaming))
      .map((m) => ({ role: m.role, content: m.content }))

    // 清空正文，但**保留已选的 Skill 胶囊**（下一轮接着用是常态）
    setInput('')
    if (ceRef.current) renderCe('')
    setBusy(true)
    setChatImages([])          // 附件是一次性的：发完就清，别留到下一轮
    const aiIdx = messages.length + 1      // 新增 user 之后的 assistant 下标
    // 消息气泡里展示：文字 + 「[附带 N 张图]」提示。
    // ⚠️ 气泡只存**文字**，图片本体走 images 字段 —— 历史轮次不再重传图，
    //    否则每轮都把整张图重新塞一遍 base64，请求体很快撑爆。
    const shown = text || `请看这 ${imgs.length} 张图`
    setMessages((m) => [
      ...m,
      { role: 'user', content: shown, images: imgs.length },
      { role: 'assistant', content: '', reasoning: '', streaming: true },
    ])

    /** 只改最后那条 assistant，不重排整个数组 —— 流式时每帧都会调用。
     *  ⚠️ reasoning / content 是**追加**：回调里不能读 state（那已经是上一帧的值），
     *  必须在 updater 内部基于「当前那条」累加。 */
    const patchLast = (fn: (m: Msg) => Partial<Msg>) =>
      setMessages((m) => {
        const cp = [...m]
        const i = cp.findIndex((x) => x.role === 'assistant' && x.streaming)
        if (i < 0) return cp
        cp[i] = { ...cp[i], ...fn(cp[i]) }
        return cp
      })

    cancelRef.current = streamChat(
      { model: chatModel, prompt: text || '请描述这张图片', history, canvasId,
        // 只有白名单非空才传：undefined = 不注入（后端据此区分两种语义）
        ...(skillPaths.length ? { skillPaths } : {}),
        /* 图片附件：走 OpenAI 多模态格式（后端 _build_content 会拼 data: 前缀，
           所以这里只给**纯 base64**，前端带前缀会被拼成 data:...;base64,data:...）。 */
        ...(imgs.length ? { images: imgs.map((x) => ({ name: x.name, mime: x.mime, b64: x.b64 })) } : {}) },
      {
        onReasoning: (t) => patchLast((m) => ({ reasoning: (m.reasoning || '') + t })),
        onDelta: (t) => patchLast((m) => ({ content: m.content + t })),
        onNotice: (msg) => patchLast((m) => ({ notice: msg })),
        onUsage: (u) => patchLast((m) => ({ usage: u })),
        onError: (msg) => patchLast((m) => ({ content: m.content || `⚠️ ${msg}` })),
        onDone: () => {
          cancelRef.current = null
          setBusy(false)
          patchLast((m) => ({ streaming: false }))
        },
      },
    )
  }

  /** 停止：真的 abort 网络请求（token 已经花出去一半，不等它跑完） */
  const stop = () => {
    cancelRef.current?.()
    cancelRef.current = null
    setBusy(false)
    setMessages((m) => {
      const cp = [...m]
      const i = cp.findIndex((x) => x.streaming)
      if (i >= 0) cp[i] = { ...cp[i], streaming: false, notice: '已停止' }
      return cp
    })
  }

  const active = accounts.find((a) => a.id === activeId)

  /** 当前选中模型的**显示名**（`custom:<id>` → 用户在设置里起的名字）。
   *  单独存一份而不是每次去查：面板打开时才拉清单，这里要立刻显示。 */
  const [modelName, setModelName] = useState('')
  useEffect(() => {
    if (!chatModel) { setModelName(''); return }
    let stop = false
    fetch('/api/chat/models')
      .then((r) => r.json())
      .then((j) => {
        if (stop) return
        const all = [...(j.chat || []), ...(j.image || []), ...(j.video || [])]
        setModelName(all.find((m: any) => m.id === chatModel)?.name || '')
      })
      .catch(() => { /* 名字取不到不影响发送 */ })
    return () => { stop = true }
  }, [chatModel])

  return (
    <aside
      /* 浮窗：截图里是浮在画布上的圆角面板，不是贴边栏。
         收起时不卸载，只是缩到 0 + 淡出 + 不吃事件 —— 状态（草稿/生成中）都留着。 */
      className="nodrag nowheel fixed z-30 flex flex-col overflow-hidden rounded-3xl border border-[var(--c-border-strong)] bg-[var(--c-app)] shadow-[var(--sh-panel)]"
      aria-hidden={!open}
      style={{
        /* 停靠 = 贴右边缘 + 占满高度（position:fixed 下 right/top/bottom 都贴边）；
           浮动 = 用拖拽得到的 left/top。 */
        ...(docked
          ? { left: 'auto' as const, right: 0, top: 0, bottom: 0, width: panelW }
          : { left: pos.x, top: pos.y, width: panelW, height: panelH }),
        borderRadius: docked ? 0 : undefined,
        transformOrigin: `${origin.x}px ${origin.y}px`,
        // 收起时缩到「和 Dock 按钮一样大」而不是缩到 0 —— 它得真的变成那个按钮，
        // 缩成 0 的话看起来就是「缩小 + 消失」，和按钮无关了。
        transform: open ? 'scale(1)' : `scale(${minScale})`,
        /* ── Genie（macOS 的「神奇效果」）近似（用户 2026-11-12）──
           ⚠️ 真正的 Genie 是**逐像素沿曲线吸入**，纯 CSS 做不到（需要 WebGL/SVG 网格变形）。
              这里用「顶部保持宽度 → 底部收成窄尖」的梯形裁切 + 整体缩小来近似：
              视觉上面板像被吸成一道往下流的液体，落点正是 Dock 按钮。
           两点必须是**同数量顶点**才能插值动画（4 点 ↔ 4 点）。
           打开时反向：从窄尖展开成矩形（同一个属性自动回放）。 */
        clipPath: open
          ? 'polygon(0% 0%, 100% 0%, 100% 100%, 0% 100%)'
          : 'polygon(45% 10%, 55% 10%, 51.5% 100%, 48.5% 100%)',
        opacity: open ? 1 : 0,
        pointerEvents: open ? 'auto' : 'none',
        visibility: open ? 'visible' : 'hidden',
        willChange: 'transform, opacity, clip-path',
        transition: open
          ? PANEL_OPEN_TRANSITION + ', clip-path ' + OPEN_MS + 'ms cubic-bezier(.18,1.22,.34,1) 50ms'
          : PANEL_CLOSE_TRANSITION + ', clip-path ' + CLOSE_MS + 'ms cubic-bezier(.55,0,.78,.42)',
      }}
      onPointerDown={(e) => e.stopPropagation()}
      onWheel={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {/* 标题栏：整体可拖动；右侧一排图标（截图顺序 + / 🕐 / 分享 / 参数 / 分屏 / 收起） */}
      <div
        className={`flex shrink-0 select-none items-center gap-2 border-b border-[var(--c-border)] px-4 ${
          docked ? 'cursor-default' : 'cursor-grab active:cursor-grabbing'}`}
        style={{ height: 44 }}
        /* 停靠时标题栏不接管拖动（位置由停靠决定） */
        onPointerDown={docked ? undefined : startDrag('move')}
        onPointerMove={docked ? undefined : onDrag}
        onPointerUp={docked ? undefined : endDrag}
        onPointerCancel={docked ? undefined : endDrag}
      >
        <span className="truncate text-[13.5px] font-medium text-[var(--c-fg)]">
          {messages.length ? '新对话' : 'AI 对话'}
        </span>
        {/* data-nodrag：这一排图标整体不参与标题栏拖动（连图标之间的空隙也不拖），
            免得点偏一点就被当成拖动起始点 */}
        <span className="ml-auto flex items-center gap-0.5" data-nodrag>
          <button className="ds-ico" title="新对话" onClick={newChat}><Plus size={15} /></button>
          <button className="ds-ico" title="历史对话"><Clock size={15} /></button>
          <button className="ds-ico" title="分享"><Share2 size={15} /></button>
          <button className="ds-ico" title="对话设置"><SlidersHorizontal size={15} /></button>
          <button className={`ds-ico ${docked ? 'ds-ico-on' : ''}`}
                  title={docked ? '取消分屏（回到浮窗）' : '分屏固定在右侧'}
                  onClick={(e) => { e.stopPropagation(); toggleDocked() }}>
            <PanelRight size={15} />
          </button>
          {/* 唯一的「退出」入口：收起 = 缩回 Dock，不是关闭 —— 没有 × 按钮 */}
          <button className="ds-ico" title="收起（缩回 Dock）"
                  onClick={(e) => { e.stopPropagation(); onCollapse() }}>
            <Minus size={15} />
          </button>
        </span>
      </div>

      <>
      {/* ── 调整大小的把手（四周 + 四角，用户 2026-11-12）──
          停靠态只保留左侧（贴右边缘，右/上/下都钉死了，拖也没意义）。 */}
      <span className="ds-rs-w nodrag nowheel" title="拖动调整宽度"
            onPointerDown={startDrag('w')}
            onPointerMove={onDrag}
            onPointerUp={endDrag}
            onPointerCancel={endDrag} />
      {!docked && (
        <>
          <span className="ds-rs-e nodrag nowheel" title="拖动调整宽度"
                onPointerDown={startDrag('e')} onPointerMove={onDrag}
                onPointerUp={endDrag} onPointerCancel={endDrag} />
          <span className="ds-rs-n nodrag nowheel" title="拖动调整高度"
                onPointerDown={startDrag('n')} onPointerMove={onDrag}
                onPointerUp={endDrag} onPointerCancel={endDrag} />
          <span className="ds-rs-nw nodrag nowheel" title="拖动调整大小"
                onPointerDown={startDrag('nw')} onPointerMove={onDrag}
                onPointerUp={endDrag} onPointerCancel={endDrag} />
          <span className="ds-rs-ne nodrag nowheel" title="拖动调整大小"
                onPointerDown={startDrag('ne')} onPointerMove={onDrag}
                onPointerUp={endDrag} onPointerCancel={endDrag} />
          <span className="ds-rs-sw nodrag nowheel" title="拖动调整大小"
                onPointerDown={startDrag('sw')} onPointerMove={onDrag}
                onPointerUp={endDrag} onPointerCancel={endDrag} />
          <span className="ds-rs-se nodrag nowheel" title="拖动调整大小"
                onPointerDown={startDrag('se')} onPointerMove={onDrag}
                onPointerUp={endDrag} onPointerCancel={endDrag} />
        </>
      )}

      {/* 消息区 */}
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3.5 py-4">
        {messages.length === 0 && (
          <div className="flex flex-col items-center pt-24">
            <span className="ds-avatar" />
            <h3 className="mt-4 text-[14px] font-medium text-[var(--c-fg)]">
              让 TV Director 辅助你的无限创意
            </h3>
            {/* ⚠️ 已按用户 2026-10-20 要求**回滚到原先布局**：
               这四条创作入口回到消息区（输入框上方），
               不要再塞进输入框内部当标签行。
               点它们的逻辑 `applySkill` 与位置无关，保持不变。 */}
            <ul className="mt-6 w-full space-y-1">
              {[
                ['选择 Skill 开始创作', Sparkles],
                ['从爆款预设开始剧本原创', Clapperboard],
                ['上传故事来改编', PenLine],
                ['批量创建分镜', LayoutGrid],
              ].map(([label, Ico]: any) => (
                <li key={label}>
                  <button className="ds-skill"
                          onClick={() => applySkill({ type: 'entry', key: label, label })}>
                    <Ico size={16} strokeWidth={1.9} className="shrink-0 opacity-75" />
                    <span className="truncate">{label}</span>
                    <ChevronRight size={14} className="ml-auto opacity-45" />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div className="max-w-[88%] break-words">
              {/* 深度思考：默认展开（正在流的时候用户想看到它在动），
                  回答结束后自动折叠成一行 —— 像 WorkBuddy 那样「思考中…」占一行 */}
              {m.role === 'assistant' && m.reasoning && (
                <details className="mb-1" open={!!m.streaming && !m.content}>
                  <summary className="ds-think-sum">
                    <Brain size={12} className="shrink-0 opacity-70" />
                    <span>{m.streaming && !m.content ? '深度思考中…' : '深度思考'}</span>
                    {m.usage?.reasoning_tokens ? (
                      <span className="ml-auto shrink-0 opacity-60">{m.usage.reasoning_tokens} tokens</span>
                    ) : null}
                  </summary>
                  <div className="ds-think-body">{m.reasoning}</div>
                </details>
              )}
              <div className={`whitespace-pre-wrap break-words rounded-xl px-3 py-2 text-[12.5px] leading-relaxed ${
                m.role === 'user'
                  ? 'bg-[var(--c-accent)] text-[var(--c-on-accent)]'
                  : m.content.startsWith('⚠️')
                    ? 'bg-[var(--c-danger-bg)] text-[var(--c-danger)]'
                    : 'bg-[var(--c-surface-2)] text-[var(--c-fg-2)]'
              }`}>
                {/* 流式但一个字都没吐：显示呼吸点，别留一个空盒子 */}
                {m.streaming && !m.content
                  ? <span className="ds-dots"><i /><i /><i /></span>
                  : m.content}
                {/* 这条带了图：给个附件角标，让用户回看时知道当时给了什么 */}
                {m.role === 'user' && !!m.images && (
                  <span className="ml-1.5 inline-flex translate-y-[1px] items-center gap-0.5
                                   align-middle text-[10.5px] opacity-75">
                    <ImageIcon size={10} /> {m.images}
                  </span>
                )}
              </div>
              {/* 回答结束后的 token 统计 */}
              {m.role === 'assistant' && m.usage && !m.streaming && (
                <div className="mt-1 text-right text-[10.5px] text-[var(--c-fg-5)]">
                  {usageLine(m.usage)}
                </div>
              )}
              {m.notice && !m.usage && (
                <div className="mt-1 text-right text-[10.5px] text-[var(--c-fg-5)]">{m.notice}</div>
              )}
            </div>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      {/* 生成进度区（用户 2026-10-18：「AI 对话框点击开启后能够获取生成进度的最新信息」）。
          ⚠️ 必须放在**消息区之后、通知条之前**：它是「画布上正在跑的任务」的实时镜像，
             独立于对话消息 —— 生成任务是在节点上点的，不是在这儿发的。 */}
      <GenProgressList />

      {/* 通知条：点「开启」真正去请求浏览器通知权限（原来是纯装饰，按钮没绑任何事件）。 */}
      {showNotifyBar && (
        <div className="mx-3 mb-2 flex items-center gap-2 rounded-xl bg-[var(--c-subtle)] px-3 py-2.5
                        text-[12px] text-[var(--c-fg-2)]">
          <span className="truncate">开启浏览器通知，及时获取最新消息</span>
          <button
            className="ds-notify-btn shrink-0"
            disabled={notifying}
            onClick={async (e) => {
              e.stopPropagation()
              setNotifying(true)
              const p = await requestNotifyPermission()
              setNotifyOn(p === 'granted')
              // 授权成功（或本来就不支持）就把提示条收起来，别一直杵在输入框上方
              if (p === 'granted' || p === 'unsupported') setShowNotifyBar(false)
              setNotifying(false)
            }}
          >{notifying ? '开启中' : '开启'}</button>
          <button className="ds-ico !h-6 !w-6 shrink-0" title="关闭提示"
                  onClick={(e) => { e.stopPropagation(); dismissNotifyBar(); setShowNotifyBar(false) }}>
            <X size={13} />
          </button>
        </div>
      )}
      {/* 已授权时给一条常驻开关，方便随时关掉系统通知 */}
      {notifyOn && !showNotifyBar && (
        <div className="mx-3 mb-1 flex items-center gap-2 px-1 text-[11px] text-[var(--c-fg-5)]">
          <span className="flex-1 truncate">浏览器通知已开启，生成完成会提醒你</span>
          <button className="ds-notify-btn shrink-0"
                  onClick={(e) => { e.stopPropagation(); dismissNotifyBar(); setNotifyOn(false) }}>
            关闭通知
          </button>
        </div>
      )}

      {/* 输入区（1:1 对齐 LibTV 截图：大圆角容器 + 占位文案 + 底部工具行 + 右下发送钮） */}
      <div className="px-3 pb-3">
        <div className="ds-input-box">
          {/* 选中的 Skill 胶囊（用户 2026-10-18：「选择的 skill 可以出现在输入框，
              点击一次删除键可以快速删除」）。
              ⚠️ 做成**独立胶囊**而不是往 textarea 里塞「【Skill：xxx】」文字：
                 纯文字标签删不掉 —— 要去框里逐字退格，漏一个右括号标签就坏了。
                 胶囊点一下 ✕ 整块消失，快且不会留残渣。
                 Skill 正文由**后端**注入（skill_paths 白名单），这里只管显示，
                 所以不必、也不应该把正文或路径写进 prompt。 */}
          {/* ⚠️⚠️ Skill 与图片附件合到**同一个标签行**（用户 2026-10-20：
               「Skill 应该插入在输入栏里面，不需要新创建一个参考栏来参考」）。
               之前是 Skill 胶囊、图片胶囊、textarea 三块**上下堆叠**，
               看起来像"输入框上面另起了个参考区"。
               ✅ 现在它们是同一个圆角框里的同一行 —— 就是"输入栏里的标签"，
                  点 ✕ 各自单独移除，互不影响。 */}
          {chatImages.length > 0 && (
          <div className="ds-chip-row">
            {/* 图片附件胶囊留在这行（缩略图，天然是一条横带）；
                Skill 胶囊已移进 textarea 内部、和正文同一行（见下方 .ds-ta-wrap）。 */}
            <ChatImageChips images={chatImages} onRemove={removeImage} />
          </div>
          )}
          {imgErr && (
            <div className="px-3 pt-1.5 text-[11px] text-[var(--c-danger)]">{imgErr}</div>
          )}
          {/* ⚠️⚠️ 输入区（contenteditable，用户 2026-10-20）
              —— Skill 胶囊可以插在**文本任意位置**（光标处），文字绕着它排。
              ⚠️ 不能再用 textarea：它内部只容得下字符，放不了胶囊元素。 */}
          <div
            ref={ceRef}
            className="ds-input-ta ds-ce"
            contentEditable={!busy}
            suppressContentEditableWarning
            data-ph="开始你的创作，或者 @ 引用工作流/节点/资源"
            role="textbox"
            aria-multiline="true"
            onInput={() => {
              const el = ceRef.current
              if (!el) return
              typingRef.current = true
              setInput(readCeText(el))
            }}
            onKeyUp={saveCaret}
            onMouseUp={saveCaret}
            onBlur={saveCaret}
            onKeyDown={(e) => {
              // ⚠️ 中文输入法组字中按 Enter 是"上屏"，绝不能当成发送
              if (e.nativeEvent.isComposing) return
              if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() }
              else if (e.key === 'Enter' && e.shiftKey) {
                e.preventDefault()
                document.execCommand('insertLineBreak')
              }
            }}
          />
          <div className="flex items-center gap-3 px-3 pb-2.5">
            {/* ＋ = 添加附件。点它展开「本地上传 / 素材库添加」两项
                （用户 2026-10-18；原来这个按钮没绑任何事件，是纯装饰）。
                ⚠️ 用显式赋值而非 toggle：面板的「点外面关闭」是 mousedown、
                   这里是 click，mousedown 先跑。两处都关的话这里读到的是
                   刚被改掉的旧值 → 取反又变 true → 面板弹回来、关不掉
                   （与 Skill / 模型面板同一个坑）。 */}
            <div className="relative">
              <button ref={attachRef}
                      className={`ds-tool ${chatImages.length ? 'text-[var(--c-accent-text)]' : ''}`}
                      title="添加图片附件"
                      data-nodrag
                      onClick={(e) => { e.stopPropagation(); setAttachMenuOpen(!attachMenuOpen) }}>
                <Plus size={16} strokeWidth={2} />
              </button>
              {attachMenuOpen && (
                <AttachPickerPanel
                  anchorRef={attachRef}
                  onClose={() => setAttachMenuOpen(false)}
                  onPickLocal={() => localInputRef.current?.click()}
                  onPickLibrary={() => setLibPanelOpen(true)}
                />
              )}
              {libPanelOpen && (
                <LibraryPickerPanel
                  anchorRef={attachRef}
                  onClose={() => setLibPanelOpen(false)}
                  onPick={(im) => addImages([im])}
                />
              )}
            </div>
            {/* 隐藏的原生 file input：点「本地上传」时由它真正弹系统文件框。
                ⚠️ accept 限死图片类型：混进来音视频会在选中时就报错，
                   比发出去被模型拒掉体验好得多。 */}
            <input ref={localInputRef} type="file" accept={IMG_ACCEPT} multiple hidden
                   onChange={(e) => {
                     onLocalFiles(e.target.files)
                     e.target.value = ''      // 允许连续选同一个文件
                   }} />
            {/* 「模型选择」：选中后按钮上直接显示模型名 —— 它本身就是入口，
                不用再去猜哪个图标是换模型的。名字可能很长，截断 + title 兜住全名。 */}
            <div className="relative">
              <button ref={modelRef}
                      className={`ds-tool !px-1 ${chatModel ? 'text-[var(--c-accent-text)]' : ''}`}
                      title={chatModel ? `当前模型：${modelName || chatModel}（点击更换）` : '选择模型'}
                      data-nodrag
                      onClick={(e) => { e.stopPropagation(); setModelPanelOpen(!modelPanelOpen) }}>
                <span className="max-w-[128px] truncate text-[12.5px]">
                  {chatModel ? (modelName || chatModel) : '模型选择'}
                </span>
                <ChevronDown size={13} className="shrink-0 opacity-55" />
              </button>
              {modelPanelOpen && (
                <ModelPickerPanel selected={chatModel} anchorRef={modelRef}
                                  onPick={(id) => setChatModel(id)}
                                  onClose={() => setModelPanelOpen(false)} />
              )}
            </div>
            {/* Sparkles = 选择 Skill。点它展开面板（已配置的技能文件 + 四条创作入口）。
                ⚠️ 用**显式赋值**而不是 `setSkillPanelOpen(v => !v)`：
                   面板内部有个「点外面关闭」的 mousedown 监听，会在按钮的 onClick
                   **之前**触发并调 onClose()。若按钮这里再 toggle 一次，
                   就变成「关→开」= 关不掉（用户报「再次点击无法关闭」，实测复现）。
                   按钮自己按「点之前的面板状态」决定开或关，两者不冲突。 */}
            <div className="relative">
              <button ref={skillRef}
                      className={`ds-tool ${activeSkills.length ? 'text-[var(--c-accent-text)]' : ''}`}
                      title={activeSkills.length
                        ? `已启用 ${activeSkills.length} 个 Skill：${activeSkills.map(s=>s.name).join('、')}（点击增删）`
                        : '选择 Skill'}
                      data-nodrag
                      onClick={(e) => { e.stopPropagation(); setSkillPanelOpen(!skillPanelOpen) }}>
                <Sparkles size={15.5} />
              </button>
              {/* ⚠️ JSX 条件块里不能塞 JSX 注释（语法错误），
                  注释必须写在条件表达式的外面 —— 就是这里。 */}
              {skillPanelOpen && (
                <SkillPickerPanel
                  selected={activeSkills.length ? activeSkills[activeSkills.length - 1].path : ''}
                  anchorRef={skillRef}
                  onPick={applySkill}
                  onClose={() => setSkillPanelOpen(false)} />
              )}
            </div>
            {/* ⚠️ 原来的「上传素材」文件夹按钮已删除（用户 2026-10-18）：
                它没有绑任何事件（纯装饰），而功能与左边 ＋ 菜单里的
                「本地上传 / 素材库添加」完全重复 —— 两个入口干同一件事，
                用户会困惑该点哪个。素材能力统一收敛到 ＋ 菜单。 */}
            {/* ⚠️ 用户 2026-10-24 QA：这里原来有个「画布手势」按钮，
                `<button className="ds-tool" title="画布手势"><Hand/></button>` ——
                **完全没有 onClick，纯装饰**（点了一点反应都没有）。
                和上面那个「上传素材」是同一个毛病；而且「移动 / 抓手工具」
                在底部 Dock 里已经有真正的入口，两个入口干同一件事会让人犹豫点哪个。
                ✅ 按本项目既定惯例（见上一条注释）删除。 */}
            <button
              /* ⚠️ 用户 2026-11-07：发送按钮统一成「圆角正方形 + 白底」
                 （基准是脚本节点的 .sc-send：9px 圆角、#f4f4f6 底、深色箭头）。
                 这里原来是 --c-surface-2 灰底，跟节点里的白底不一致。 */
              className="ml-auto flex h-8 w-8 items-center justify-center rounded-[9px]
                         bg-[#f4f4f6] text-[#17171a] transition
                         hover:brightness-105 active:scale-95
                         disabled:cursor-not-allowed disabled:opacity-30"
              title={busy ? '停止' : (input.trim() ? '发送（Enter）' : '选择模型后即可发送')}
              onClick={busy ? stop : send}
              disabled={!busy && (!input.trim() || !chatModel)}
            >
              {busy ? <Square size={13} fill="currentColor" />
                     : <ArrowUp size={17} strokeWidth={2.2} />}
            </button>
          </div>
          {/* 没选模型时的引导（截图里底栏那一行也承担这个提示） */}
          {!chatModel && (
            <div className="px-3 pb-2.5 text-[11px] text-[var(--c-fg-5)]">
              先点「模型选择」挑一个模型
            </div>
          )}
        </div>
      </div>
      {/* 底部高度把手（停靠时满高、拖不动，直接不渲染） */}
      {!docked && (
        <span className="ds-rs-h nodrag nowheel" title="拖动调整高度"
              onPointerDown={startDrag('s')}
              onPointerMove={onDrag}
              onPointerUp={endDrag}
              onPointerCancel={endDrag} />
      )}
      </>

      {/* 删除确认弹窗（替代原生 confirm）。portal 到 body，
          避免被对话栏的 overflow/transform 裁掉。 */}
    </aside>
  )
}

/* ══ 生成进度列表 ═══════════════════════════════════════════════════════
   画布上正在跑/刚跑完的生成任务（图片、视频…），在这里实时显示。
   数据来自 `genProgress.ts` 的模块级真值 —— 节点组件只管上报，这里只读。

   ⚠️ 为什么不让节点直接把消息塞进对话 messages：
     · 生成任务是在**节点**上点的，不是在这儿发的，混进对话记录会串；
     · 任务完成有先后、多任务并行，卡片要能各自独立更新和消亡；
     · 面板收起/展开不能丢状态（模块级真值天然满足，组件 state 会被卸载清掉）。 */

/** 单个任务卡片。running 时进度条会自己走，完成后变绿/红。 */
function GenTaskRow({ t }: { t: GenTask }) {
  const running = t.status === 'running'
  const failed = t.status === 'error'
  const sec = elapsedSec(t)
  const color = failed
    ? 'var(--c-danger)'
    : running
      ? 'var(--c-accent-text)'
      : 'var(--c-success, #3fb950)'
  return (
    <div className="rounded-xl border border-[var(--c-border)] bg-[var(--c-surface-2)] px-3 py-2.5">
      <div className="flex items-center gap-2">
        <span className="text-[12px] font-medium text-[var(--c-fg-2)]">
          {kindLabel(t.kind)}生成
        </span>
        <span className="ml-auto shrink-0 text-[11px] tabular-nums" style={{ color }}>
          {running ? `${t.pct}%` : failed ? '失败' : '完成'}
        </span>
      </div>

      {/* 标题（提示词 / 文件名），最多两行 */}
      <div className="mt-1 line-clamp-2 break-words text-[11.5px] leading-snug text-[var(--c-fg-5)]">
        {failed && t.error ? t.error : t.title}
      </div>

      {/* 进度条：running 才显示，completed 直接显示一条满格更省事 */}
      <div className="mt-2 h-1 overflow-hidden rounded-full bg-[var(--c-border)]">
        <div
          className="h-full rounded-full transition-[width] duration-300 ease-out"
          style={{ width: `${running ? t.pct : failed ? 100 : 100}%`, background: color }}
        />
      </div>

      <div className="mt-1.5 flex items-center gap-2 text-[10.5px] text-[var(--c-fg-5)]">
        <span className="tabular-nums">{running ? `已用 ${sec}s` : `耗时 ${sec}s`}</span>
        {!running && !failed && t.fileId && (
          <span className="ml-auto shrink-0 opacity-70">已存入素材库</span>
        )}
      </div>
    </div>
  )
}

function GenProgressList() {
  const tasks = useGenTasks()
  if (tasks.length === 0) return null
  /* running 的排前面，其次按开始时间倒序 —— 最新鲜的进度永远在最上面。 */
  const sorted = [...tasks].sort((a, b) => {
    const ar = a.status === 'running' ? 0 : 1
    const br = b.status === 'running' ? 0 : 1
    return ar !== br ? ar - br : b.startedAt - a.startedAt
  })
  const runningCount = tasks.filter((t) => t.status === 'running').length
  return (
    <div className="mx-3 mb-2 space-y-1.5">
      <div className="flex items-center gap-1.5 px-0.5 text-[11px] text-[var(--c-fg-5)]">
        {runningCount > 0
          ? <><Loader2 size={11} className="animate-spin" />{runningCount} 个任务生成中</>
          : '最近的生成'}
      </div>
      {sorted.map((t) => <GenTaskRow key={t.key} t={t} />)}
    </div>
  )
}
