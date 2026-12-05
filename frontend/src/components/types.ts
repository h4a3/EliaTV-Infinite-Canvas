export interface WorkbenchNodeData {
  title: string
  content: string
  fileId: string | null
  meta: Record<string, unknown>
  width: number | null
  height: number | null
  [key: string]: unknown
}
