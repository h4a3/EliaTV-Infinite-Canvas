// AI 对话栏的「选择模型」面板 —— 点正方体图标展开。
//
// 形态照用户给的截图：顶部标题「选择模型」+ 文本/图片/视频 三个分类 tab，
// 下面是可滚动的列表，每行 = 图标 + 名称 + 说明 + 右侧「+」（已选中的显示 ✓）。
//
// ⚠️ **不内置任何模型来源**：数据来自 `/api/chat/models`，也就是用户在
// 「设置 → 外接模型」里自己配置的那些 OpenAI 兼容模型。列表为空时给一个
// 明确的下一步提示，而不是空白面板让人以为坏了。
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Box, Clapperboard, Loader2, MessageSquare, Plus, RefreshCw, Check, Zap } from 'lucide-react'
import { useAnchoredPanelPos } from '../anchoredPanel'

export type ModelKind = 'chat' | 'image' | 'video'

export interface ModelRow {
  id: string
  model: string
  name: string
  kind: string
  speed?: {
    first_token_ms?: number | null
    tokens_per_sec?: number | null
    total_ms?: number
    output_tokens?: number
    at?: string
  } | null
}

const TABS: { key: ModelKind; label: string }[] = [
  { key: 'chat', label: '文本' },
  { key: 'image', label: '图片' },
  { key: 'video', label: '视频' },
]

/** 按模型名挑个图标（不引 nodes.tsx 的 ModelIcon —— 那边是组件内私有的） */
function KindIcon({ kind, name }: { kind: string; name: string }) {
  const n = (name || '').toLowerCase()
  if (kind === 'video' || n.includes('seedance') || n.includes('video')) {
    return <span className="mp-ico"><Clapperboard size={15} /></span>
  }
  if (kind === 'image' || n.includes('seedream') || n.includes('flux') || n.includes('image')) {
    return <span className="mp-ico"><Box size={15} /></span>
  }
  if (n.includes('deepseek')) return <span className="mp-ico"><Zap size={15} /></span>
  return <span className="mp-ico"><MessageSquare size={15} /></span>
}

/** 测速结果的一行小字；没测过就不显示（不占地方、不误导） */
function SpeedHint({ s }: { s: ModelRow['speed'] }) {
  if (!s) return null
  if (s.tokens_per_sec) {
    return <span className="mp-speed">{s.tokens_per_sec} tok/s</span>
  }
  if (s.first_token_ms != null) {
    return <span className="mp-speed">首字 {(s.first_token_ms / 1000).toFixed(1)}s</span>
  }
  return null
}

export default function ModelPickerPanel(
  { selected, onPick, onClose, anchorRef }:
  {
    selected: string
    onPick: (id: string) => void
    onClose: () => void
    /** 正方体按钮的 ref：面板靠它算位置。传 ref 而不是自己在 DOM 里找父元素 —— */
    anchorRef: React.RefObject<HTMLElement | null>
  },
) {
  const [tab, setTab] = useState<ModelKind>('chat')
  const [data, setData] = useState<Record<ModelKind, ModelRow[]> | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const boxRef = useRef<HTMLDivElement>(null)
  /* 定位逻辑抽到 `anchoredPanel.ts`（Skill 面板要用同一套）。
     ⚠️ 面板必须 portal 到 body + fixed：aside 上有 transform:scale()，
     不 portal 的话 fixed 的参照系会变成 aside，坐标直接翻倍飞出屏幕。
     位置必须 JS 算并做视口翻转，纯 CSS 一定会溢出（详见那个文件里的注释）。 */
  const pos = useAnchoredPanelPos(anchorRef, 334)

  const load = () => {
    setBusy(true); setErr('')
    fetch('/api/chat/models')
      .then((r) => r.json())
      .then((j) => {
        setData({ chat: j.chat || [], image: j.image || [], video: j.video || [] })
        setBusy(false)
      })
      .catch((e) => { setErr(String(e.message || e)); setBusy(false) })
  }
  useEffect(load, [])

  // 点外面收起
  useEffect(() => {
    const h = (e: MouseEvent) => {
      const t = e.target as Node | null
      if (!t) return
      if (boxRef.current?.contains(t)) return
      // ⚠️⚠️ **锚点按钮必须放行**（用户 2026-10-18：再次点击按钮要能收起面板）。
      //   这里是 mousedown、按钮那边是 click，**mousedown 先跑**。若两处都关，
      //   按钮 onClick 里 `setModelPanelOpen(!open)` 读到的
      //   **是被 mousedown 刚改成 false 的旧值** → 取反又变 true → 面板弹回来，
      //   表现就是「再点一下关不掉」（实测 Playwright 真实鼠标点击复现，
      //   而 `el.click()` 不触发 mousedown 所以看起来正常 —— 别被这个假象骗了）。
      //   与 SkillPickerPanel / AttachPickerPanel 是同一个坑，三处要一起改。
      if (anchorRef.current?.contains(t)) return
      onClose()
    }
    // setTimeout：等这一帧的 onClick 先跑完，否则刚点开就被自己那次点击关掉
    const t = setTimeout(() => document.addEventListener('mousedown', h), 0)
    return () => { clearTimeout(t); document.removeEventListener('mousedown', h) }
  }, [onClose, anchorRef])

  // Esc 关闭
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', h)
    return () => document.removeEventListener('keydown', h)
  }, [onClose])

  const list = (data?.[tab] || []).slice()
  const total = data ? data.chat.length + data.image.length + data.video.length : 0

  /* ⚠️⚠️ 内容没到位就**整个面板都不渲染**（用户 2026-10-18：
     「展开过程抖动再停止」）。之前是「先渲染一个只有『加载中』的小面板」，
     于是：① 首帧量到的是加载态的 89px 高 → 按它定位 → 底边偏了 79px；
     ② 列表加载完变 437px → 重定位 → **底边又跑掉 260px**。
     帧采样实测 111 帧里底边变了 8 次，肉眼就是「抖」。
     ✅ 本机 fetch 只要几十毫秒，等内容到齐再一次性出现，感知不到等待，
        而且出现时高度就是最终值 → 一次定位到位、零抖动。
     ⚠️ 用 `busy && !data` 而不是 `busy`：切分类时不能把面板卸载掉。 */
  if (busy && !data) return null

  return createPortal(
    /* ⚠️ portal 到 body + fixed：位置才相对**视口**。
       放在 aside 里会被它的 transform 变成相对 aside，坐标直接翻倍飞出屏幕。 */
    <div ref={boxRef} className="mp-panel nodrag nowheel"
         // ⚠️ `pos.ready` 为 false 时保持隐藏：内容是异步加载的，高度会变；
         //   先显示再重定位 → 用户看到面板「先在这、又跳到那」。
         //   等尺寸稳定（连续两次高度差≤1px）才一次性出现在最终位置。
         // ⚠️ 用 `bottom` 锚定（不是 top）：底边永远贴住按钮，内容变高也不动 → 零抖动。
         style={pos ? { left: pos.left, bottom: pos.bottom, maxHeight: pos.maxH } : { visibility: 'hidden' }}
         onWheel={(e) => e.stopPropagation()}
         onDoubleClick={(e) => e.stopPropagation()}>
      <div className="mp-head">
        <span className="mp-title">选择模型</span>
        <button className="mp-refresh" title="重新读取模型列表" onClick={load}>
          <RefreshCw size={12} className={busy ? 'animate-spin' : ''} />
        </button>
      </div>

      <div className="mp-tabs">
        {TABS.map((t) => (
          <button key={t.key}
                  className={`mp-tab ${tab === t.key ? 'on' : ''}`}
                  onClick={() => setTab(t.key)}>
            {t.label}
            {data && data[t.key].length > 0 && <span className="mp-tab-n">{data[t.key].length}</span>}
          </button>
        ))}
      </div>

      {busy && !data && (
        <div className="mp-empty"><Loader2 size={14} className="animate-spin" /> 正在读取模型…</div>
      )}

      {!busy && err && (
        <div className="mp-empty">
          <div>读取失败：{err}</div>
          <button className="mp-retry" onClick={load}>重试</button>
        </div>
      )}

      {!busy && !err && data && total === 0 && (
        <div className="mp-empty">
          <div>还没有可用的模型</div>
          <div className="mp-empty-hint">
            去「设置 → 模型与账号 → 外接模型」添加一个 OpenAI 兼容的模型，
            画布这边就会出现。文本、图片、视频按用途自动分好类。
          </div>
        </div>
      )}

      {list.length > 0 && (
        <div className="mp-sec">{TABS.find((t) => t.key === tab)!.label}</div>
      )}
      <div className="mp-list">
        {list.map((m) => {
          const on = selected === m.id
          return (
            <button key={m.id} className={`mp-item ${on ? 'active' : ''}`}
                    title={m.model} onClick={() => { onPick(m.id); onClose() }}>
              <KindIcon kind={m.kind} name={m.name} />
              <span className="mp-txt">
                <b>{m.name}</b>
                <i>{m.model}</i>
              </span>
              <SpeedHint s={m.speed} />
              <span className="mp-add">{on ? <Check size={13} /> : <Plus size={13} />}</span>
            </button>
          )
        })}
      </div>
    </div>,
    document.body,
  )
}
