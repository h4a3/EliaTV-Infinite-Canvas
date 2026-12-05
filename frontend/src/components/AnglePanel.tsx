/**
 * 图片节点「多角度」面板。
 *
 * 1:1 移植 BeefTV `canvas-node-angle-scene.tsx` + `canvas-angle-scene.css`
 * （MIT）的交互规格，但**不引入 three / react-three-fiber**——
 * 原实现本身就是纯 CSS 3D（`perspective` + `transform-style: preserve-3d`
 * + 六面 `translateZ`），复制即可，效果等同。
 *
 * 实测移植的常量（来自对方源码）：
 *   rotateMin/Max = -180 / 180   （水平全环，便于「背面」绕到主体后方）
 *   tiltMin/Max   = -60 / +60    （俯仰范围）
 *   rotateStep / tiltStep = 5度
 *   cubeSize = 100，六面 = translateZ(50px) + 各轴 rotate
 *   orbitRing = 0..165 每 15 度一个环，共 12+12
 *   cameraOrbitRadius = 75
 *   距离档位：≤3 近景 / ≥7 全景 / 中间中景
 *   6 个预设：正面 左侧 右侧 背面 俯拍 仰拍
 *
 * 两种模式：
 *   camera  相机模式 —— 主体居中 + 轨道环 + 相机图标环绕（拍人物/物体）
 *   skybox  天空盒模式 —— 图贴在立方体正面，转的是立方体（做环境/全景）
 */
import { useCallback, useEffect, useRef, useState, type CSSProperties } from 'react'
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp, X, RotateCcw, Send } from 'lucide-react'

const ROTATE_MIN = -180, ROTATE_MAX = 180
const TILT_MIN = -60, TILT_MAX = 60
const STEP = 5
const CUBE = 100
const ORBIT_RADIUS = 75
const RING_ANGLES = [0, 15, 30, 45, 60, 75, 90, 105, 120, 135, 150, 165] as const

export interface AngleParams {
  horizontalAngle: number
  pitchAngle: number
  cameraDistance: number
  wideAngle: boolean
  mode: 'camera' | 'skybox'
}

const PRESETS = [
  { label: '正面', h: 0, p: 0 },
  { label: '左侧', h: -90, p: 0 },
  { label: '右侧', h: 90, p: 0 },
  { label: '背面', h: 180, p: 0 },
  { label: '俯拍', h: 0, p: 60 },
  { label: '仰拍', h: 0, p: -60 },
] as const

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
const snap = (v: number, lo: number, hi: number) => Math.round(clamp(v, lo, hi))

function distLabel(v: number) {
  if (v <= 3) return '近景'
  if (v >= 7) return '全景'
  return '中景'
}

/** 距离带来的主体缩放：近处小一点、远处正常（对齐对方 visualScale） */
function visualScale(d: number) {
  if (d <= 3) return 0.78
  if (d >= 7) return 1
  return 0.88
}

/** 主体框按原图等比缩放，最长边不超过 64px */
function subjectSize(w: number, h: number) {
  const s = Math.min(64 / Math.max(1, w), 64 / Math.max(1, h))
  return { width: Math.max(20, Math.round(w * s)), height: Math.max(20, Math.round(h * s)) }
}

export default function AnglePanel({
  imageSrc, onClose, onConfirm,
}: {
  imageSrc: string
  onClose: () => void
  onConfirm: (p: AngleParams) => void
}) {
  const [params, setParams] = useState<AngleParams>({
    horizontalAngle: 45, pitchAngle: 0, cameraDistance: 4.8,
    wideAngle: false, mode: 'camera',
  })
  const [dragging, setDragging] = useState(false)
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null)
  const sceneRef = useRef<HTMLDivElement>(null)
  const dragPointer = useRef<number | null>(null)
  const dragStart = useRef<{ x: number; y: number; h: number; p: number } | null>(null)
  // 指针移动时用 ref 读最新值，避免闭包读到旧 state
  const pRef = useRef(params)
  pRef.current = params

  useEffect(() => {
    setNatural(null)
    let cancelled = false
    const img = new Image()
    img.onload = () => { if (!cancelled) setNatural({ w: img.naturalWidth, h: img.naturalHeight }) }
    img.src = imageSrc
    return () => { cancelled = true }
  }, [imageSrc])

  const update = <K extends keyof AngleParams>(k: K, v: AngleParams[K]) =>
    setParams((c) => ({ ...c, [k]: v }))

  // ── 拖动：水平 dx/1.8 度，垂直 dy/2.2 度（天空盒模式下方向相反）──
  const onMove = useCallback((e: PointerEvent) => {
    if (dragPointer.current !== e.pointerId) return
    const s = dragStart.current
    if (!s) return
    const cur = pRef.current
    const h = snap(s.h + (e.clientX - s.x) / 1.8, ROTATE_MIN, ROTATE_MAX)
    const dy = e.clientY - s.y
    const pitch = snap(s.p + (cur.mode === 'skybox' ? dy / 2.2 : -dy / 2.2), TILT_MIN, TILT_MAX)
    pRef.current = { ...cur, horizontalAngle: h, pitchAngle: pitch }
    setParams(pRef.current)
  }, [])

  const onUp = useCallback((e: PointerEvent) => {
    if (dragPointer.current !== e.pointerId) return
    dragPointer.current = null
    dragStart.current = null
    setDragging(false)
    const el = sceneRef.current
    if (el?.hasPointerCapture?.(e.pointerId)) {
      try { el.releasePointerCapture(e.pointerId) } catch { /* ignore */ }
    }
  }, [])

  useEffect(() => {
    if (!dragging) return
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onUp)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onUp)
    }
  }, [dragging, onMove, onUp])

  const onDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest('.ang-dir')) return
    e.preventDefault(); e.stopPropagation()
    dragPointer.current = e.pointerId
    dragStart.current = { x: e.clientX, y: e.clientY, h: params.horizontalAngle, p: params.pitchAngle }
    setDragging(true)
    try { e.currentTarget.setPointerCapture(e.pointerId) } catch { /* ignore */ }
  }

  const bump = (dh: number, dp: number) => {
    setParams((c) => ({
      ...c,
      horizontalAngle: snap(c.horizontalAngle + dh, ROTATE_MIN, ROTATE_MAX),
      pitchAngle: snap(c.pitchAngle + dp, TILT_MIN, TILT_MAX),
    }))
  }

  const { horizontalAngle: rot, pitchAngle: tilt, cameraDistance: dist, mode } = params
  const scale = visualScale(dist)
  const subj = natural ? subjectSize(natural.w, natural.h) : { width: 56, height: 56 }
  const activePreset = PRESETS.find((p) => p.h === rot && p.p === tilt)
  const cubeStyle = { width: CUBE, height: CUBE, ['--cube-half' as string]: `${CUBE / 2}px` } as CSSProperties
  const trans = dragging ? 'none' : 'transform 120ms ease-out'

  const dirButtons = (
    <>
      <button className="ang-dir is-up" title="俯仰 +" onClick={() => bump(0, STEP)}><ChevronUp size={14} /></button>
      <button className="ang-dir is-down" title="俯仰 −" onClick={() => bump(0, -STEP)}><ChevronDown size={14} /></button>
      <button className="ang-dir is-left" title="左转" onClick={() => bump(-STEP, 0)}><ChevronLeft size={14} /></button>
      <button className="ang-dir is-right" title="右转" onClick={() => bump(STEP, 0)}><ChevronRight size={14} /></button>
    </>
  )

  return (
    <div className="ang-panel nodrag nowheel" onDoubleClick={(e) => e.stopPropagation()}>
      {/* 顶栏：模式切换 + 预设 + 关闭 */}
      <div className="ang-bar">
        <button className={`ang-tab ${mode === 'camera' ? 'active' : ''}`}
                onClick={(e) => { e.stopPropagation(); update('mode', 'camera') }}>相机</button>
        <button className={`ang-tab ${mode === 'skybox' ? 'active' : ''}`}
                onClick={(e) => { e.stopPropagation(); update('mode', 'skybox') }}>天空盒</button>
        <span className="ang-sep" />
        {PRESETS.map((p) => (
          <button key={p.label}
                  className={`ang-preset ${activePreset?.label === p.label ? 'active' : ''}`}
                  onClick={(e) => { e.stopPropagation(); setParams((c) => ({ ...c, horizontalAngle: p.h, pitchAngle: p.p })) }}>
            {p.label}
          </button>
        ))}
        <button className="ang-icon" title="重置"
                onClick={(e) => { e.stopPropagation(); setParams((c) => ({ ...c, horizontalAngle: 45, pitchAngle: 0, cameraDistance: 4.8 })) }}>
          <RotateCcw size={12} />
        </button>
        <button className="ang-icon ml-auto" title="关闭" onClick={(e) => { e.stopPropagation(); onClose() }}>
          <X size={12} />
        </button>
      </div>

      {/* 3D 场景 */}
      <div className="ang-stage">
        {mode === 'skybox' ? (
          <div ref={sceneRef} className={`ang-scene is-skybox ${dragging ? 'is-dragging' : ''}`}
               style={{ perspective: 900 }} onPointerDown={onDown}>
            <div className="ang-cube-wrap" style={{ transition: trans, transform: `scale(${scale}) rotateX(${-tilt}deg) rotateY(${rot}deg)` }}>
              <div className="ang-cube" style={cubeStyle}>
                <div className="ang-face is-front has-image"><img src={imageSrc} alt="" draggable={false} /></div>
                <div className="ang-face is-back"><span>背面</span></div>
                <div className="ang-face is-right"><span>右侧</span></div>
                <div className="ang-face is-left"><span>左侧</span></div>
                <div className="ang-face is-top"><span>顶面</span></div>
                <div className="ang-face is-bottom"><span>底面</span></div>
              </div>
            </div>
            {dirButtons}
          </div>
        ) : (
          <div ref={sceneRef} className={`ang-scene is-camera ${dragging ? 'is-dragging' : ''}`}
               style={{ perspective: 1200 }} onPointerDown={onDown}>
            <div className="ang-subject-wrap">
              <div className="ang-subject" style={{ ...subj, transition: trans, transform: `scale(${scale})` }}>
                <img src={imageSrc} alt="" draggable={false} />
              </div>
            </div>
            {/* 轨道环：12 个水平 + 12 个垂直 */}
            <div className="ang-orbit" aria-hidden>
              <div className="ang-orbit-core" style={{ transform: `rotateY(${rot}deg) rotateX(${tilt}deg)`, transition: trans }}>
                {RING_ANGLES.map((d) => (
                  <div key={`y${d}`} className="ang-ring" style={{ transform: `rotateY(${d}deg)` }} />
                ))}
                {RING_ANGLES.map((d) => (
                  <div key={`x${d}`} className="ang-ring" style={{ transform: `rotateX(${d}deg)` }} />
                ))}
              </div>
            </div>
            {/* 相机图标：绕主体转，视线始终朝向中心 */}
            <div className="ang-cam-layer">
              <div className="ang-cam-pivot" style={{ transform: `rotateX(${tilt}deg) rotateY(${rot}deg)` }}>
                <div className="ang-cam" style={{ transform: `translateZ(${ORBIT_RADIUS}px)`, transition: trans }}>
                  <div className="ang-cam-body is-front" />
                  <div className="ang-cam-body is-back" />
                  <div className="ang-cam-body is-top" />
                  <div className="ang-cam-body is-bottom" />
                  <div className="ang-cam-body is-left" />
                  <div className="ang-cam-body is-right" />
                </div>
              </div>
            </div>
            {dirButtons}
          </div>
        )}
      </div>

      {/* 底部：视角读数 + 距离滑杆 + 广角 + 确认 */}
      <div className="ang-foot">
        <span className="ang-readout">
          {activePreset?.label || '自定义'}
          <i>水平 {rot}° · 俯仰 {tilt}°</i>
        </span>
        <label className="ang-slider" title={`相机距离：${distLabel(dist)}`}>
          <span>距离</span>
          <input type="range" min={2} max={8} step={0.1} value={dist}
                 onClick={(e) => e.stopPropagation()}
                 onChange={(e) => update('cameraDistance', Number(e.target.value))} />
          <em>{distLabel(dist)}</em>
        </label>
        <button className={`ang-check ${params.wideAngle ? 'active' : ''}`}
                onClick={(e) => { e.stopPropagation(); update('wideAngle', !params.wideAngle) }}>
          广角
        </button>
        <button className="ang-confirm" onClick={(e) => { e.stopPropagation(); onConfirm(params) }}>
          <Send size={12} /> 写进提示词
        </button>
      </div>
    </div>
  )
}