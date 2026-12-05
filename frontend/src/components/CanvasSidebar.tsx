// 画布左侧功能栏（对齐 LibTV 左栏形态）：添加 / 工作流 / 资产 / 历史记录 / 教程
// 每个分组都是真实功能入口，不放占位假按钮。
import { useState, type ReactNode } from 'react'
import {
  BookOpen, ChevronDown, FolderOpen, History, PanelLeftClose, Plus, Workflow,
} from 'lucide-react'
import { NODE_MENU } from './nodeMenu'

interface Props {
  /** 在画布中心添加一个节点 */
  onAddNode: (type: string) => void
  /** 打开素材库浮层 */
  onOpenLibrary: () => void
  /** 打开实时日志浮层 */
  onOpenLog: () => void
  /** 收起整个功能栏 */
  onCollapse: () => void
}

/** 真实快捷键表（写的是代码里实际绑定的键，不是抄来的） */
const SHORTCUTS: [string, string][] = [
  ['Ctrl + Z / Ctrl + Y', '撤销 / 重做'],
  ['Ctrl + C / Ctrl + V', '复制 / 粘贴节点'],
  ['Shift + 左键拖动', '框选节点'],
  ['Ctrl + 0', '适应屏幕'],
  ['双击空白处', '添加节点'],
  ['右键空白处', '添加节点 / 上传文件'],
  ['Delete', '删除选中节点'],
]

function Section({
  title, icon: Icon, defaultOpen = false, children,
}: {
  title: string
  icon: typeof Plus
  defaultOpen?: boolean
  children: ReactNode
}) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className="border-b border-[var(--c-border)]/60 last:border-b-0">
      <button
        className="flex w-full items-center gap-2 px-3 py-2.5 text-left transition hover:bg-[var(--c-hover)]"
        onClick={() => setOpen(!open)}
      >
        <Icon size={14} className="shrink-0 text-[var(--c-fg-4)]" />
        <span className="flex-1 text-[12.5px] text-[var(--c-fg-2)]">{title}</span>
        <ChevronDown size={13}
                     className={`shrink-0 text-[var(--c-fg-5)] transition-transform ${open ? '' : '-rotate-90'}`} />
      </button>
      {open && <div className="px-3 pb-3">{children}</div>}
    </div>
  )
}

export default function CanvasSidebar({ onAddNode, onOpenLibrary, onOpenLog, onCollapse }: Props) {
  return (
    <aside className="flex w-56 shrink-0 flex-col border-r border-[var(--c-border)] bg-[var(--c-app)]">
      <div className="flex h-10 shrink-0 items-center justify-between px-3">
        <span className="text-[12px] font-medium text-[var(--c-fg-3)]">工作区</span>
        <button className="node-toolbar-btn !h-7 !w-7" title="收起功能栏" onClick={onCollapse}>
          <PanelLeftClose size={14} />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {/* 添加：四类节点，可点击（画布中心）或拖拽（指定位置） */}
        <Section title="添加" icon={Plus} defaultOpen>
          <div className="space-y-1">
            {NODE_MENU.map((m) => (
              <button
                key={m.type}
                draggable
                onDragStart={(e) => e.dataTransfer.setData('application/canvas-node', m.type)}
                onClick={() => onAddNode(m.type)}
                title={`${m.label}：${m.desc}（可拖到画布指定位置）`}
                className="flex w-full cursor-grab items-center gap-2.5 rounded-lg border border-[var(--c-border)] bg-[var(--c-surface)] px-2.5 py-2 text-left transition hover:border-[var(--c-accent)]/50 active:cursor-grabbing"
              >
                <m.icon size={14} className="shrink-0 text-[var(--c-accent)]" />
                <span className="min-w-0">
                  <span className="block truncate text-[12px] text-[var(--c-fg)]">{m.label}</span>
                  <span className="block truncate text-[10.5px] text-[var(--c-fg-5)]">{m.desc}</span>
                </span>
              </button>
            ))}
          </div>
        </Section>

        {/* 工作流：P1 才实现保存/复用，这里如实说明，不放假按钮 */}
        <Section title="工作流" icon={Workflow}>
          <p className="text-[11px] leading-5 text-[var(--c-fg-5)]">
            框选一组节点 → 按住右下角小点拖动松手 → 菜单里的「创建工作流」保存为模板，之后可在这里一键调出、整组重跑。
            <br />
            <span className="text-[var(--c-fg-4)]">（该功能规划中，尚未实现）</span>
          </p>
        </Section>

        {/* 资产：打开素材库（含上传/生成的图片与视频） */}
        <Section title="资产" icon={FolderOpen}>
          <button className="btn w-full justify-center !py-1.5 text-[11.5px]" onClick={onOpenLibrary}>
            打开素材库
          </button>
          <p className="mt-2 text-[11px] leading-5 text-[var(--c-fg-5)]">
            所有上传与 AI 生成的图片 / 视频都在这里，可预览、可删除。
          </p>
        </Section>

        {/* 历史记录：打开实时日志（生成任务与账号调度都在里面） */}
        <Section title="历史记录" icon={History}>
          <button className="btn w-full justify-center !py-1.5 text-[11.5px]" onClick={onOpenLog}>
            打开运行日志
          </button>
          <p className="mt-2 text-[11px] leading-5 text-[var(--c-fg-5)]">
            豆包生图 / 视频任务、DeepSeek 调用与系统事件都按时间记录在这里。
          </p>
        </Section>

        {/* 教程：快捷键速查 */}
        <Section title="教程" icon={BookOpen}>
          <dl className="space-y-1.5">
            {SHORTCUTS.map(([k, v]) => (
              <div key={k} className="flex items-start gap-2">
                <dt className="shrink-0 rounded border border-[var(--c-border)] bg-[var(--c-surface)] px-1.5 py-0.5 text-[10.5px] text-[var(--c-fg-3)]">
                  {k}
                </dt>
                <dd className="pt-0.5 text-[11px] leading-4 text-[var(--c-fg-4)]">{v}</dd>
              </div>
            ))}
          </dl>
        </Section>
      </div>
    </aside>
  )
}
