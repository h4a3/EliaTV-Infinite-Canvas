/**
 * 分镜三步向导（1:1 复刻用户给的 4 张截图）
 *
 *  ① 确认镜头   —— 一张可编辑的分镜表（镜号/时长/画面描述/景别/光影氛围/对白·旁白/音效/运镜/最终提示词/操作）
 *  ② 准备资产   —— 角色 / 场景 / 道具 三组，「＋ 新增」上传图片
 *  ③ 合成提示词 —— 同一张表，最终提示词列高亮；逐镜「待生成提示词」或「一键合成全部提示词」
 *                  → 弹「合成最终提示词」浮层（全选 / 模型 / 智能合成 / 自动拼接 / 确认合成）
 *
 * 完成时把分镜写成一颗「脚本生成器」文本节点（由调用方 onDone 处理）。
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  Check, ChevronDown, Loader2, Plus, Sparkles, X, Info, MoreHorizontal, Trash2,
} from 'lucide-react'
import { api, fileRaw } from '../api'

export type SbwShot = {
  id: string
  no: string
  duration: string
  desc: string
  shot: string
  light: string
  dialogue: string
  sfx: string
  move: string
  final: string
}

const blankShot = (no: number): SbwShot => ({
  id: `s${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`,
  no: String(no), duration: '5s', desc: '', shot: '', light: '',
  dialogue: '', sfx: '', move: '', final: '',
})

/** 每镜资产：三组，各存已上传的图片 */
type SbwAssets = {
  role: { id: string; name: string }[]
  scene: { id: string; name: string }[]
  prop: { id: string; name: string }[]
}

const ASSET_GROUPS: { key: keyof SbwAssets; label: string }[] = [
  { key: 'role', label: '角色' },
  { key: 'scene', label: '场景' },
  { key: 'prop', label: '道具' },
]

const STEPS = ['确认镜头', '准备资产', '合成提示词']

/** 本地拼接：不动模型，把现有字段按模板拼成一条最终提示词 */
function concatPrompt(s: SbwShot): string {
  const bits = [
    s.shot && `${s.shot}`,
    s.light && `${s.light}`,
    s.desc,
    s.move && `运镜：${s.move}`,
    s.dialogue && `台词：${s.dialogue}`,
    s.sfx && `音效：${s.sfx}`,
  ].filter(Boolean)
  return bits.join('，')
}

export default function StoryboardWizard(
  { open, onClose, initial, onDone }:
  {
    open: boolean
    onClose: () => void
    initial: SbwShot[]
    /** 点「确认合成」后回调：把最终分镜交回去落成文本节点 */
    onDone: (shots: SbwShot[], assets: SbwAssets) => void
  },
) {
  const [step, setStep] = useState(0)
  const [shots, setShots] = useState<SbwShot[]>([])
  const [assets, setAssets] = useState<SbwAssets>({ role: [], scene: [], prop: [] })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  // 合成浮层
  const [mergeOpen, setMergeOpen] = useState(false)
  const [picked, setPicked] = useState<string[]>([])
  const [mode, setMode] = useState<'smart' | 'concat'>('smart')
  const upRef = useRef<Record<string, HTMLInputElement | null>>({})

  /* 打开时用外部数据初始化；没有就放一行空镜 */
  useEffect(() => {
    if (!open) return
    setStep(0); setErr(''); setMergeOpen(false)
    setShots(initial.length ? initial.map((x, i) => ({ ...x, no: x.no || String(i + 1) })) : [blankShot(1)])
  }, [open])   // eslint-disable-line react-hooks/exhaustive-deps

  const doneCount = useMemo(() => shots.filter((s) => s.final.trim()).length, [shots])

  if (!open) return null

  const patch = (id: string, k: keyof SbwShot, v: string) =>
    setShots((old) => old.map((s) => (s.id === id ? { ...s, [k]: v } : s)))

  const addShot = () => setShots((old) => [...old, blankShot(old.length + 1)])
  const delShot = (id: string) => setShots((old) =>
    (old.length <= 1 ? old : old.filter((s) => s.id !== id).map((s, i) => ({ ...s, no: String(i + 1) }))))

  const addAsset = async (key: keyof SbwAssets, f: File) => {
    try {
      const up = await api.upload(f, 'image')
      setAssets((old) => ({ ...old, [key]: [...old[key], { id: up.id, name: up.name }] }))
    } catch { setErr('资产上传失败') }
  }

  /** 调模型批量合成（一次请求，返回逐镜文本）；失败回落到本地拼接 */
  const smartMerge = async (ids: string[]): Promise<Record<string, string>> => {
    const targets = shots.filter((s) => ids.includes(s.id))
    const payload = targets.map((s, i) => ({
      i: i + 1, 景别: s.shot, 光影: s.light, 画面: s.desc, 运镜: s.move,
      台词: s.dialogue, 音效: s.sfx, 时长: s.duration,
    }))
    const r = await api.post('/api/deepseek/chat', {
      account_id: '',
      prompt: `你是 AI 视频提示词工程师。把下面 ${targets.length} 个分镜，各自合成**一条**可直接用于文生视频的中文提示词。
要求：单条 40–80 字；包含景别、主体与动作、环境与光影、运镜（含起点→停止点）、必要的台词或音效线索；不要编号、不要解释、不要 Markdown。
只输出 JSON 数组，元素是字符串，顺序与输入一致。\n\n分镜：\n${JSON.stringify(payload)}`,
      canvas_id: (window.location.hash.match(/#\/c\/([a-z0-9]+)/) || [])[1],
      model_type: 'default',
      use_skill: true,
      skill_paths: [],
      skill_mode: 'chat',
    })
    const txt = String(r?.text || '')
    const a = txt.indexOf('[')
    const b = txt.lastIndexOf(']')
    const arr = JSON.parse(txt.slice(a, b + 1)) as string[]
    const out: Record<string, string> = {}
    targets.forEach((s, i) => { if (arr[i]) out[s.id] = String(arr[i]).trim() })
    return out
  }

  const runMerge = async (ids: string[]) => {
    if (!ids.length) return
    setBusy(true); setErr('')
    try {
      let map: Record<string, string> = {}
      if (mode === 'smart') {
        try { map = await smartMerge(ids) }
        catch { map = {} }   // 模型不可用 → 回落本地拼接，不打断用户
      }
      const next = shots.map((s) => {
        if (!ids.includes(s.id)) return s
        return { ...s, final: map[s.id] || concatPrompt(s) }
      })
      setShots(next)
      setMergeOpen(false)
      // 全部合成完 → 交回上游落节点并关闭
      if (next.every((s) => s.final.trim())) finish(next)
    } catch (e) {
      setErr(`${(e as Error).message || e}（合成失败，可改用「自动拼接」）`)
    } finally { setBusy(false) }
  }

  const finish = (list: SbwShot[]) => {
    onDone(list, assets)
    onClose()
  }

  return createPortal(
    <div className="sbw-mask" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className="sbw-panel" onMouseDown={(e) => e.stopPropagation()}>
        {/* 顶部：步骤条 + 进度 + 关闭 */}
        <div className="sbw-top">
          <div className="sbw-steps">
            {STEPS.map((label, i) => (
              <div key={label} className={`sbw-step ${i === step ? 'is-on' : ''} ${i < step ? 'is-done' : ''}`}>
                <span className="sbw-badge">{i < step ? <Check size={11} /> : i + 1}</span>
                <span className="sbw-step-label">{label}</span>
                <span className="sbw-step-sub">
                  {i === 0 ? `${shots.length} 个镜头待核对`
                    : i === 1 ? '暂无资产'
                      : `${doneCount}/${shots.length} 已合成`}
                </span>
                {i < STEPS.length - 1 && <i className="sbw-line" />}
              </div>
            ))}
          </div>
          <span className="sbw-progress">{doneCount}/{shots.length} 完成后可批量生成视频</span>
          <button className="sbw-x" title="关闭" onClick={onClose}><X size={15} /></button>
        </div>

        {/* 内容区 */}
        <div className="sbw-body">
          {step === 1 ? (
            <div className="sbw-assets">
              {ASSET_GROUPS.map((g) => (
                <div key={g.key} className="sbw-asset-group">
                  <div className="sbw-asset-title">{g.label}</div>
                  <div className="sbw-asset-grid">
                    {assets[g.key].map((a) => (
                      <div key={a.id} className="sbw-asset-tile">
                        <img src={fileRaw(a.id)} alt={a.name} draggable={false} />
                        <button className="sbw-asset-x" title="移除"
                                onClick={() => setAssets((old) => ({
                                  ...old, [g.key]: old[g.key].filter((x) => x.id !== a.id),
                                }))}><X size={10} /></button>
                      </div>
                    ))}
                    <button className="sbw-asset-add" title={`新增${g.label}`}
                            onClick={() => upRef.current[g.key]?.click()}>
                      <Plus size={16} />
                      <span>新增</span>
                    </button>
                    <input ref={(el) => { upRef.current[g.key] = el }} type="file" accept="image/*" hidden
                           onChange={(e) => {
                             const f = e.target.files?.[0]
                             e.target.value = ''
                             if (f) void addAsset(g.key, f)
                           }} />
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="sbw-table-wrap">
              <table className="sbw-table">
                <thead>
                  <tr>
                    <th style={{ width: 56 }}>镜号</th>
                    <th style={{ width: 56 }}>时长</th>
                    <th>画面描述</th>
                    <th style={{ width: 90 }}>景别</th>
                    <th style={{ width: 110 }}>光影氛围</th>
                    <th style={{ width: 120 }}>对白·旁白</th>
                    <th style={{ width: 90 }}>音效</th>
                    <th style={{ width: 110 }}>运镜</th>
                    <th style={{ width: 130 }} className={step === 2 ? 'is-hl' : ''}>最终提示词</th>
                    <th style={{ width: 64 }}>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {shots.map((s) => (
                    <tr key={s.id}>
                      <td className="is-c">{s.no}</td>
                      <td><input value={s.duration} onChange={(e) => patch(s.id, 'duration', e.target.value)} /></td>
                      <td><input value={s.desc} placeholder="这一镜看得见的画面与动作"
                                 onChange={(e) => patch(s.id, 'desc', e.target.value)} /></td>
                      <td><input value={s.shot} onChange={(e) => patch(s.id, 'shot', e.target.value)} /></td>
                      <td><input value={s.light} onChange={(e) => patch(s.id, 'light', e.target.value)} /></td>
                      <td><input value={s.dialogue} onChange={(e) => patch(s.id, 'dialogue', e.target.value)} /></td>
                      <td><input value={s.sfx} onChange={(e) => patch(s.id, 'sfx', e.target.value)} /></td>
                      <td><input value={s.move} onChange={(e) => patch(s.id, 'move', e.target.value)} /></td>
                      <td className={step === 2 ? 'is-hl' : ''}>
                        {s.final
                          ? <input value={s.final} onChange={(e) => patch(s.id, 'final', e.target.value)} />
                          : <button className="sbw-gen1" disabled={busy}
                                    onClick={() => void runMerge([s.id])}>待生成提示词</button>}
                      </td>
                      <td className="is-c">
                        <button className="sbw-rowmenu" title="删除这一镜"
                                onClick={() => delShot(s.id)}><Trash2 size={12} /></button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {err && <div className="sbw-err">{err}</div>}
        </div>

        {/* 底部 */}
        <div className="sbw-foot">
          {step === 0 ? (
            <>
              <button className="sbw-ghost" onClick={addShot}><Plus size={13} /> 添加镜头</button>
              <button className="sbw-primary" onClick={() => setStep(1)}>下一步：准备资产</button>
            </>
          ) : step === 1 ? (
            <>
              <span className="sbw-hint"><Check size={12} /> 资产已生成，如再次生成将会覆盖之前的图片/场景/道具等资产</span>
              <button className="sbw-primary" onClick={() => setStep(2)}>下一步：合成提示词</button>
            </>
          ) : (
            <>
              <span className="sbw-hint">合成完成后会写成一颗「脚本生成器」文本节点</span>
              <button className="sbw-primary" disabled={busy}
                      onClick={() => { setPicked(shots.map((s) => s.id)); setMergeOpen(true) }}>
                一键合成全部提示词
              </button>
            </>
          )}
        </div>

        {/* 合成浮层 */}
        {mergeOpen && (
          <div className="sbw-modal-mask" onMouseDown={(e) => { if (e.target === e.currentTarget) setMergeOpen(false) }}>
            <div className="sbw-modal">
              <div className="sbw-modal-head">
                <b>合成最终提示词</b>
                <Info size={12} className="opacity-50" />
                <button className="sbw-x ml-auto" onClick={() => setMergeOpen(false)}><X size={14} /></button>
              </div>
              <div className="sbw-modal-list">
                {shots.map((s) => {
                  const on = picked.includes(s.id)
                  return (
                    <label key={s.id} className="sbw-modal-row">
                      <input type="checkbox" checked={on}
                             onChange={() => setPicked((old) =>
                               on ? old.filter((x) => x !== s.id) : [...old, s.id])} />
                      <span>镜头{s.no}</span>
                      <span className="sbw-modal-dim">({s.duration})</span>
                      <button className="sbw-modal-detail" onClick={(e) => e.preventDefault()}>详情</button>
                    </label>
                  )
                })}
              </div>
              <div className="sbw-modal-foot">
                <label className="sbw-modal-all">
                  <input type="checkbox"
                         checked={picked.length === shots.length}
                         onChange={(e) => setPicked(e.target.checked ? shots.map((s) => s.id) : [])} />
                  全选镜头
                </label>
                <span className="sbw-modal-dim">已选{picked.length}/{shots.length}</span>
                <span className="sbw-model"><Sparkles size={12} /> GVLM 3.1 <ChevronDown size={11} /></span>
                <span className="sbw-modes">
                  <button className={mode === 'smart' ? 'is-on' : ''} onClick={() => setMode('smart')}>智能合成</button>
                  <button className={mode === 'concat' ? 'is-on' : ''} onClick={() => setMode('concat')}>自动拼接</button>
                </span>
                <button className="sbw-primary !h-7" disabled={busy || !picked.length}
                        onClick={() => void runMerge(picked)}>
                  {busy ? <Loader2 size={13} className="animate-spin" /> : '确认合成'}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>,
    document.body,
  )
}
