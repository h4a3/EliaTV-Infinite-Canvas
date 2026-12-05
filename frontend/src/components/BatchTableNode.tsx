/**
 * 批量创作表节点（batch-table）。
 *
 * 结构 1:1 对齐 BeefTV `canvas-batch-table-node.tsx`：
 *   标题条 → 操作栏（并发 / 参考列数 / 模型 / 比例 / 同步连线 / 添加任务 / 生成）
 *   → 全局提示词行 → 可滚动表格（行 × 参考图列）
 * 差异：对方用「连线端口」选参考图；我方用「同步连线」从已有连线批量填充
 *       + 每格点击上传，等效且更直接。
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Minus, Play, Plus, RefreshCw, Rows3, Trash2, Upload, X,
} from 'lucide-react'
import { Handle, Position, useReactFlow, useNodes, type NodeProps } from '@xyflow/react'
import { api, fileRaw } from '../api'
import {
  addRefColumn, emptyBatchTable, fillFromImages, moveRefCell, patchRow,
  promptForRow, readyCount, refColumnsOf, removeRefColumn, setRefCell,
  MAX_REF_COLUMNS, type BatchTableData,
} from '../batchTable'
import { findFreeSpot, currentViewRect, DEFAULT_SIZE } from '../placement'
import { IMAGE_MODELS, imgModelLabel, useApp } from '../store'

const BT_W = 1280
const BT_H = 560

export default function BatchTableNode({ id, data }: NodeProps) {
  const rf = useReactFlow()
  const allNodes = useNodes()
  const d = data as any
  const defaultImageModel = useApp((s) => s.imageModel)

  const [table, setTable] = useState<BatchTableData>(
    () => (d?.meta?.batchTable as BatchTableData) || emptyBatchTable(3))
  const [concurrency, setConcurrency] = useState(2)
  const [msg, setMsg] = useState('')
  const [dragging, setDragging] = useState<{ row: string; col: number } | null>(null)
  const [dropAt, setDropAt] = useState<{ row: string; col: number } | null>(null)
  const [picker, setPicker] = useState<{ row: string; col: number } | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const pendingCell = useRef<{ row: string; col: number } | null>(null)
  const [extImg, setExtImg] = useState<{ id: string; name: string }[]>([])

  // 外接生图模型（设置 → 外接模型里 kind==='image' 的）
  useEffect(() => {
    api.get('/api/custom-models')
      .then((r: any) => setExtImg(
        (r.models || []).filter((m: any) => m.kind === 'image')
          .map((m: any) => ({ id: m.id, name: m.name || m.model }))))
      .catch(() => setExtImg([]))
  }, [])

  const flash = useCallback((m: string) => {
    setMsg(m)
    window.setTimeout(() => setMsg(''), 2600)
  }, [])

  // 持久化：走 Editor 的 node:update 通道
  useEffect(() => {
    const t = window.setTimeout(() => {
      window.dispatchEvent(new CustomEvent('node:update', {
        detail: { id, patch: { meta: { ...(d?.meta || {}), batchTable: table } } },
      }))
    }, 600)
    return () => window.clearTimeout(t)
    // d?.meta 每次渲染都变，刻意不纳入依赖，避免无限触发
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [table, id])

  const cols = refColumnsOf(table)
  const self = allNodes.find((n) => n.id === id)
  const w = (self?.width as number) || (d?.width as number) || BT_W
  const h = (self?.height as number) || (d?.height as number) || BT_H

  /** 画布图片节点 id → fileId */
  const fileOf = useCallback((nodeId: string) => {
    const n = allNodes.find((x) => x.id === nodeId)
    return (n?.data as any)?.fileId || ''
  }, [allNodes])

  const imageNodes = useMemo(
    () => allNodes.filter((n) => n.type === 'image' && (n.data as any)?.fileId),
    [allNodes])

  /** 在表右侧铺一个新节点（结果图 / 上传图），自动避开已有节点 */
  const spawnNear = useCallback((make: (pos: { x: number; y: number }) => any) => {
    const base = self?.position || { x: 0, y: 0 }
    const size = DEFAULT_SIZE.image || { w: 580, h: 320 }
    const anchor = { x: base.x + (w as number) + 60, y: base.y }
    const spot = findFreeSpot(rf.getNodes(), anchor, size,
      rf.getZoom() || 1, currentViewRect(rf.getViewport()))
    rf.setNodes((nds: any[]) => [...nds, make(spot)])
  }, [self, w, rf])

  /** 同步连线：把与本表相连的图片节点按顺序填进格子 */
  const syncConnections = () => {
    const linked = new Set<string>()
    rf.getEdges().forEach((e) => {
      if (e.source === id || e.target === id) {
        const other = e.source === id ? e.target : e.source
        const n = allNodes.find((x) => x.id === other)
        if (n?.type === 'image' && (n.data as any)?.fileId) linked.add(other)
      }
    })
    const ids = imageNodes.map((n) => n.id).filter((i) => linked.has(i))
    if (!ids.length) { flash('没有与本表相连的图片节点'); return }
    setTable((t) => fillFromImages(t, ids))
    flash(`已同步 ${ids.length} 张参考图`)
  }

  const watchRow = async (rowId: string, taskId: string) => {
    if (!taskId) return
    for (let i = 0; i < 200; i++) {
      await new Promise((r) => setTimeout(r, 2500))
      try {
        const t = await api.get(`/api/tasks/${taskId}`)
        if (t.status === 'done' && t.result?.file_id) {
          const fid = t.result.file_id
          setTable((tb) => patchRow(tb, rowId, { status: 'done', outputFileId: fid, taskId: '' }))
          spawnNear((pos) => ({
            id: `bn${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`,
            type: 'image', position: pos,
            data: { title: '批量结果', content: '', fileId: fid,
                    width: 580, height: 320, meta: { batchFrom: id } },
          }))
          return
        }
        if (['failed', 'error'].includes(t.status)) {
          setTable((tb) => patchRow(tb, rowId, {
            status: 'failed', error: String(t.error || '生成失败').slice(0, 100), taskId: '',
          }))
          return
        }
      } catch { /* 下一轮再试 */ }
    }
    setTable((tb) => patchRow(tb, rowId, { status: 'failed', error: '等待超时', taskId: '' }))
  }

  /** 提交全部就绪行（并发受限） */
  /* 重入锁：避免连点把整批任务提交两遍 */
  const batchLockRef = useRef(false)
  /* 本次批次的幂等前缀：**一次点击生成一次**，同一批内的行共用它。
     同一行若重试复用同一个 key → 后端去重，不会重复计费。 */
  const batchRunRef = useRef('')

  const generate = async () => {
    if (batchLockRef.current) return
    const model = (d?.meta?.batchModel as string) || defaultImageModel || ''
    if (!model) { flash('请先在上方选择生图模型'); return }
    const ratio = (d?.meta?.batchRatio as string) || '1:1'
    const pending = table.rows.filter((r) => r.status !== 'done' && promptForRow(table, r).trim())
    if (!pending.length) { flash('没有可生成的任务行（每行需要提示词）'); return }

    /* ⚠️ 加锁必须放在**校验之后**：上面那些 early return 不会释放锁，
       提前加锁会让一次参数没填好的点击把整批永久锁死。 */
    batchLockRef.current = true
    batchRunRef.current = Date.now().toString(36)

    const cvId = (window.location.hash.match(/#\/c\/([a-z0-9]+)/) || [])[1] || ''
    let running = 0
    const queue = [...pending]

    const one = async (row: typeof queue[number]) => {
      setTable((t) => patchRow(t, row.id, { status: 'running', error: '' }))
      try {
        const r = await api.post('/api/generate/image', {
          canvas_id: cvId, source_node_id: id,
          prompt: promptForRow(table, row),
          ratio,
          provider: model.startsWith('custom:') ? 'custom' : 'doubao',
          model,
          ref_file_ids: row.inputNodeIds.map(fileOf).filter(Boolean),
          // 同一批次内保持稳定：重试/重跑同一行不会变成新任务
          client_op_id: `${id}:${row.id}:${batchRunRef.current}`,
          // 批量是「用户明确要每一行都出图」→ 不该被内容级去重吞掉
          // （两行提示词相同时，第二行会被当成重复提交 → 少出一张图）
          force: true,
          params: { count: 1 },
        })
        const taskId = String(r?.task_id || '')
        setTable((t) => patchRow(t, row.id, { taskId }))
        await watchRow(row.id, taskId)
      } catch (e) {
        setTable((t) => patchRow(t, row.id, {
          status: 'failed', error: String((e as Error).message || e).slice(0, 100), taskId: '',
        }))
      }
    }

    const worker = async () => {
      while (queue.length) {
        if (running >= concurrency) { await new Promise((r) => setTimeout(r, 150)); continue }
        const row = queue.shift()!
        running++
        try { await one(row) } finally { running-- }
      }
    }
    await Promise.all(Array.from({ length: Math.min(concurrency, 4) }, worker))
    batchLockRef.current = false      // 批次结束 → 释放重入锁
    flash('批量生成结束')
  }

  /** 上传参考图 → 变成图片节点 → 填入该格 */
  const uploadTo = async (file: File) => {
    const cell = pendingCell.current
    pendingCell.current = null
    if (!cell) return
    try {
      const up = await api.upload(file, 'image')
      const nid = `bn${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`
      spawnNear((pos) => ({
        id: nid, type: 'image', position: pos,
        data: { title: up.name, content: '', fileId: up.id,
                width: 580, height: 320, meta: { uploaded: true } },
      }))
      setTable((t) => setRefCell(t, cell.row, cell.col, nid))
      flash('已上传并填入该格')
    } catch (e) { flash(`上传失败：${(e as Error).message}`) }
  }

  const setMeta = (k: string, v: string) => {
    window.dispatchEvent(new CustomEvent('node:update', {
      detail: { id, patch: { meta: { ...(d?.meta || {}), [k]: v } } },
    }))
  }

  const gridCols = `minmax(220px,1.7fr) repeat(${cols.length},112px) 40px`
  const doneCount = table.rows.filter((r) => r.status === 'done').length
  const connected = table.rows.reduce((s, r) => s + r.inputNodeIds.filter(Boolean).length, 0)

  return (
    <div className="canvas-node bt-root relative flex flex-col overflow-hidden"
         style={{ width: w, height: h }}>
      <Handle type="target" position={Position.Left} />

      <div className="node-title">
        <Rows3 size={12} className="shrink-0" />
        <span className="truncate">批量创作表</span>
        <span className="node-title-dim ml-auto whitespace-nowrap">
          {doneCount}/{table.rows.length} 完成 · 已连 {connected}
        </span>
      </div>

      {/* 操作栏 */}
      <div className="bt-bar nodrag" onPointerDown={(e) => e.stopPropagation()}>
        <label className="bt-fld" title="同时提交多少行">
          <span>并发</span>
          <input type="number" min={1} max={6} value={concurrency}
                 onChange={(e) => setConcurrency(Math.max(1, Math.min(6, Number(e.target.value) || 1)))} />
        </label>
        <div className="bt-fld">
          <span>{cols.length}/{MAX_REF_COLUMNS} 组参考</span>
          <button className="bt-ico" title="减少一组参考图" disabled={cols.length <= 1}
                  onClick={() => setTable((t) => removeRefColumn(t))}><Minus size={12} /></button>
          <button className="bt-ico" title="新增参考图" disabled={cols.length >= MAX_REF_COLUMNS}
                  onClick={() => setTable((t) => addRefColumn(t))}><Plus size={12} /></button>
        </div>

        <select className="bt-sel" value={(d?.meta?.batchModel as string) || ''}
                onChange={(e) => setMeta('batchModel', e.target.value)}>
          <option value="">选择生图模型…</option>
          {IMAGE_MODELS.map((m) => (
            <option key={m.value} value={m.value}>{m.label}</option>
          ))}
          {extImg.length > 0 && <optgroup label="外接模型">
            {extImg.map((m) => <option key={m.id} value={`custom:${m.id}`}>{m.name}</option>)}
          </optgroup>}
        </select>
        <select className="bt-sel" value={(d?.meta?.batchRatio as string) || '1:1'}
                onChange={(e) => setMeta('batchRatio', e.target.value)}>
          {['16:9', '9:16', '1:1', '4:3', '3:4', '3:2', '2:3'].map((r) => (
            <option key={r} value={r}>{r}</option>
          ))}
        </select>

        <div className="ml-auto flex items-center gap-1.5">
          {msg && <span className="bt-msg">{msg}</span>}
          <button className="btn !px-2 !py-1 text-[11px]" onClick={syncConnections}>
            <RefreshCw size={12} /> 同步连线
          </button>
          <button className="btn !px-2 !py-1 text-[11px]"
                  onClick={() => setTable((t) => ({
                    ...t, rows: [...t.rows, {
                      id: `br${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`,
                      prompt: '', inputNodeIds: cols.map(() => ''), status: 'idle' as const,
                    }],
                  }))}>
            <Plus size={12} /> 添加任务
          </button>
          <button className="btn btn-primary !px-2.5 !py-1 text-[11px]"
                  onClick={generate} disabled={!readyCount(table)}>
            <Play size={12} /> 生成 {readyCount(table) || ''}
          </button>
        </div>
      </div>

      {/* 全局提示词 */}
      <div className="bt-global nodrag" onPointerDown={(e) => e.stopPropagation()}>
        <span className="bt-global-lb">全局提示词</span>
        <input value={table.globalPrompt}
               placeholder="填了则覆盖每一行的提示词（留空则用各行自己的）"
               onChange={(e) => setTable((t) => ({ ...t, globalPrompt: e.target.value }))} />
      </div>

      {/* 表格 */}
      <div className="bt-body nodrag nowheel"
           onPointerDown={(e) => e.stopPropagation()}
           onWheel={(e) => e.stopPropagation()}>
        <div className="bt-head" style={{ gridTemplateColumns: gridCols }}>
          <span className="bt-th">任务提示词</span>
          {cols.map((c, i) => <span key={c.id} className="bt-th">参考图 {i + 1}</span>)}
          <span className="bt-th" />
        </div>

        {table.rows.map((row, ri) => (
          <div key={row.id} className="bt-row" style={{ gridTemplateColumns: gridCols }}>
            <div className="bt-cell bt-cell-txt">
              <textarea value={row.prompt}
                        placeholder={table.globalPrompt ? '（用全局提示词）' : `第 ${ri + 1} 行提示词`}
                        onChange={(e) => setTable((t) => ({
                          ...t, rows: t.rows.map((r) => r.id === row.id
                            ? { ...r, prompt: e.target.value } : r),
                        }))} />
              {row.error && <span className="bt-err">{row.error}</span>}
              {row.status === 'running' && <span className="bt-run">生成中…</span>}
            </div>

            {cols.map((c, ci) => {
              const nid = row.inputNodeIds[ci]
              const fid = nid ? fileOf(nid) : ''
              const isDrop = dropAt?.row === row.id && dropAt?.col === ci
              const isDrag = dragging?.row === row.id && dragging?.col === ci
              return (
                <div key={c.id}
                     className={`bt-cell bt-cell-ref ${isDrop ? 'is-drop' : ''} ${isDrag ? 'is-drag' : ''}`}
                     draggable={!!fid}
                     onDragStart={() => setDragging({ row: row.id, col: ci })}
                     onDragEnd={() => { setDragging(null); setDropAt(null) }}
                     onDragOver={(e) => { e.preventDefault(); setDropAt({ row: row.id, col: ci }) }}
                     onDragLeave={() => setDropAt(null)}
                     onDrop={(e) => {
                       e.preventDefault()
                       if (dragging) setTable((t) => moveRefCell(t, dragging.row, dragging.col, row.id, ci))
                       setDragging(null); setDropAt(null)
                     }}
                     onClick={() => { pendingCell.current = { row: row.id, col: ci }; fileRef.current?.click() }}
                     onDoubleClick={() => setPicker({ row: row.id, col: ci })}
                     title={fid ? '单击替换 · 双击从画布选 · 可拖到其它格子交换'
                              : '单击上传 · 双击从画布选'}>
                  {fid ? <img src={fileRaw(fid)} alt="" draggable={false} />
                       : <span className="bt-cell-empty"><Upload size={13} /></span>}
                  {fid && (
                    <button className="bt-cell-x"
                            onClick={(e) => { e.stopPropagation(); setTable((t) => setRefCell(t, row.id, ci, '')) }}>
                      <X size={10} />
                    </button>
                  )}
                </div>
              )
            })}

            <div className="bt-cell bt-cell-ops">
              <button className="bt-ico" title="删除该行"
                      onClick={() => setTable((t) => ({ ...t, rows: t.rows.filter((r) => r.id !== row.id) }))}>
                <Trash2 size={12} />
              </button>
            </div>
          </div>
        ))}

        {table.rows.length === 0 && <div className="bt-empty">还没有任务</div>}
      </div>

      <input ref={fileRef} type="file" accept="image/*" hidden
             onChange={(e) => { const f = e.target.files?.[0]; if (f) uploadTo(f); e.target.value = '' }} />

      {/* 画布图片快速选择 */}
      {picker && (
        <div className="bt-picker" onClick={() => setPicker(null)}>
          <div className="bt-picker-panel" onClick={(e) => e.stopPropagation()}>
            <div className="bt-picker-head">
              从画布选择（{imageNodes.length} 张）
              <button className="bt-ico" onClick={() => setPicker(null)}><X size={12} /></button>
            </div>
            <div className="bt-picker-grid">
              {imageNodes.map((n) => (
                <button key={n.id} className="bt-picker-item"
                        title={(n.data as any)?.title}
                        onClick={() => {
                          setTable((t) => setRefCell(t, picker.row, picker.col, n.id))
                          setPicker(null)
                        }}>
                  <img src={fileRaw((n.data as any).fileId)} alt="" />
                </button>
              ))}
              {!imageNodes.length && <p className="bt-empty">画布上还没有图片节点</p>}
            </div>
          </div>
        </div>
      )}

      <Handle type="source" position={Position.Right} />
    </div>
  )
}