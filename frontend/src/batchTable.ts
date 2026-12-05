/**
 * 批量创作表（batch-table 节点的数据逻辑）。
 *
 * 移植自 BeefTV `web/src/lib/canvas/canvas-batch-table.ts`（MIT，193 行）
 * 的核心算法，按我方节点模型改写。
 *
 * 概念：一张表 = N 个任务行 × M 组参考图列。
 *   · **全局提示词**填了就用它覆盖每行，否则用行自己的提示词
 *     （BeefTV：`batchPromptForRow` = `globalPrompt?.trim() || row.prompt`）
 *   · 单元格存的是**图片节点的 id**（不是 fileId），这样连线能自动带过来
 *   · 缩略图支持跨行跨列交换（`moveBatchReferenceCell`）
 */

export interface BatchRefColumn {
  id: string
  label: string
}

export interface BatchRow {
  id: string
  prompt: string
  /** 每格存一个图片节点 id，空串表示未填 */
  inputNodeIds: string[]
  /** 生成的产物 fileId（成功回填） */
  outputFileId?: string
  /** 该行的任务 id（提交后回填，用于轮询与幂等） */
  taskId?: string
  status?: 'idle' | 'running' | 'done' | 'failed'
  error?: string
}

export interface BatchTableData {
  globalPrompt: string
  refColumns: BatchRefColumn[]
  rows: BatchRow[]
  /** 统一参数（提交时带给后端） */
  model?: string
  ratio?: string
}

export const MIN_REF_COLUMNS = 1
export const MAX_REF_COLUMNS = 6

export function defaultRefColumns(): BatchRefColumn[] {
  return [
    { id: 'ref-1', label: '参考图 1' },
    { id: 'ref-2', label: '参考图 2' },
    { id: 'ref-3', label: '参考图 3' },
  ]
}

export function refColumnsOf(table?: BatchTableData): BatchRefColumn[] {
  return table?.refColumns?.length ? table.refColumns : defaultRefColumns()
}

export function emptyBatchTable(rows = 3): BatchTableData {
  return {
    globalPrompt: '',
    refColumns: defaultRefColumns(),
    rows: Array.from({ length: rows }, () => ({
      id: `br${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`,
      prompt: '',
      inputNodeIds: ['', '', ''],
      status: 'idle' as const,
    })),
  }
}

/** 该行实际使用的提示词：全局优先（对齐 BeefTV batchPromptForRow） */
export function promptForRow(t: BatchTableData, row: BatchRow): string {
  return (t.globalPrompt || '').trim() || row.prompt
}

/** 该行是否就绪：有提示词（或有全局提示词）且至少一张参考图 */
export function rowReady(t: BatchTableData, row: BatchRow): boolean {
  const hasPrompt = !!promptForRow(t, row).trim()
  const hasRefs = row.inputNodeIds.some(Boolean)
  return hasPrompt && hasRefs
}

export function readyCount(t: BatchTableData): number {
  return t.rows.filter((r) => rowReady(t, r) && r.status !== 'done').length
}

/** 加一列参考图 */
export function addRefColumn(t: BatchTableData): BatchTableData {
  const cols = refColumnsOf(t)
  if (cols.length >= MAX_REF_COLUMNS) return t
  const nextCols = [...cols, { id: `ref-${cols.length + 1}`, label: `参考图 ${cols.length + 1}` }]
  return {
    ...t,
    refColumns: nextCols,
    rows: t.rows.map((r) => ({ ...r, inputNodeIds: [...r.inputNodeIds, ''] })),
  }
}

/** 减一列参考图（至少保留 1 列） */
export function removeRefColumn(t: BatchTableData): BatchTableData {
  const cols = refColumnsOf(t)
  if (cols.length <= MIN_REF_COLUMNS) return t
  const nextCols = cols.slice(0, -1)
  return {
    ...t,
    refColumns: nextCols,
    rows: t.rows.map((r) => ({ ...r, inputNodeIds: r.inputNodeIds.slice(0, -1) })),
  }
}

/**
 * 缩略图跨行跨列交换（BeefTV `moveBatchReferenceCell`）。
 * 源格为空则不动；交换而非覆盖，避免误丢图。
 */
export function moveRefCell(
  t: BatchTableData,
  fromRowId: string, fromCol: number,
  toRowId: string, toCol: number,
): BatchTableData {
  if (fromRowId === toRowId && fromCol === toCol) return t
  if (fromCol < 0 || toCol < 0) return t
  const src = t.rows.find((r) => r.id === fromRowId)
  const dst = t.rows.find((r) => r.id === toRowId)
  if (!src || !dst) return t
  const srcId = src.inputNodeIds[fromCol]
  if (!srcId) return t
  const dstId = dst.inputNodeIds[toCol]
  return {
    ...t,
    rows: t.rows.map((r) => {
      if (r.id === fromRowId) {
        const cells = [...r.inputNodeIds]
        cells[fromCol] = dstId || ''
        return { ...r, inputNodeIds: cells }
      }
      if (r.id === toRowId) {
        const cells = [...r.inputNodeIds]
        cells[toCol] = srcId
        return { ...r, inputNodeIds: cells }
      }
      return r
    }),
  }
}

/** 从画布上的图片节点填表（BeefTV「同步连线」）：
 *  按连线顺序取前 N 张图，逐行填入。 */
export function fillFromImages(
  t: BatchTableData, imageNodeIds: string[],
): BatchTableData {
  if (!imageNodeIds.length) return t
  const cols = refColumnsOf(t).length
  const rows = t.rows.map((r, ri) => {
    const cells = [...r.inputNodeIds]
    // 逐行轮转填充，让每行都有图
    for (let c = 0; c < cols; c++) {
      const idx = ri * cols + c
      if (imageNodeIds[idx]) cells[c] = imageNodeIds[idx]
    }
    return { ...r, inputNodeIds: cells }
  })
  return { ...t, rows }
}

/** 单格换图 / 填图 */
export function setRefCell(
  t: BatchTableData, rowId: string, col: number, nodeId: string,
): BatchTableData {
  return {
    ...t,
    rows: t.rows.map((r) => {
      if (r.id !== rowId) return r
      const cells = [...r.inputNodeIds]
      cells[col] = nodeId
      return { ...r, inputNodeIds: cells }
    }),
  }
}

/** 行状态回填（提交/轮询后更新） */
export function patchRow(
  t: BatchTableData, rowId: string,
  patch: Partial<BatchRow>,
): BatchTableData {
  return {
    ...t,
    rows: t.rows.map((r) => (r.id === rowId ? { ...r, ...patch } : r)),
  }
}