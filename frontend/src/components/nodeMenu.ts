// 画布可添加的节点类型：左栏「添加」分组、右键菜单、拉线松手菜单共用
import { FileText, Film, Image as ImageIcon, Music, ScrollText, Table2 } from 'lucide-react'

export interface NodeMenuItem {
  type: string
  label: string
  desc: string
  icon: typeof FileText
}

export const NODE_MENU: NodeMenuItem[] = [
  { type: 'text', label: '文本节点', desc: '编写内容 / 生成分镜提示词 / 反推图片', icon: FileText },
  { type: 'image', label: '图片节点', desc: '上传素材 / AI 生图（图生图，多参考图）', icon: ImageIcon },
  { type: 'video', label: '视频节点', desc: 'AI 生成视频（豆包 Seedance）', icon: Film },
  { type: 'audio', label: '音频节点', desc: '上传音频素材', icon: Music },
  { type: 'script', label: '脚本节点', desc: '把剧本拆成分镜表格（时长/画面/角色/景别/运镜）', icon: ScrollText },
  { type: 'batch-table', label: '批量创作表', desc: '一次跑多个任务：全局提示词 + 多组参考图 + 并发生成', icon: Table2 },
]
