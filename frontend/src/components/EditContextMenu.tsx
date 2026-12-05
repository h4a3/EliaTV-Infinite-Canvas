// 输入框的右键菜单（用户 2026-10-18 给的 LibTV 截图）。
//
// 形态：复制 / 剪切 / 粘贴 / 全选，右边带快捷键提示。
//
// ⚠️ 为什么必须自己做：输入框（input / textarea / contenteditable）**不阻止右键冒泡**，
//   右键会一路传到画布 → 弹出「画布右键菜单」（上传/添加节点/粘贴…），两个菜单叠一起。
//   浏览器默认的编辑菜单是系统级的、还带地址栏标题，**没法对齐设计**。
//
// ⚠️ 为什么用**捕获阶段 + document 全局**、而不是给每个输入框加 prop：
//   ① React Flow 在节点层接管 `contextmenu`，挂在具体元素上的 React onContextMenu
//      经常**收不到**事件（实测视频节点的输入框上绑了也没生效）；
//   ② 输入控件种类多：视频节点用 `<input>`，文本/音频/脚本用 `<textarea>`，
//      还有 contenteditable 的 —— 逐个加 prop 覆盖不全、也容易漏。
//   ✅ 在 document 捕获阶段拦下 + stopPropagation()，一处覆盖全部输入控件。
import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

interface Pos { x: number; y: number }

/* ── 剪贴板 ────────────────────────────────────────────────────────
   ⚠️ 桌面端（Electron）**必须走 Electron 的 clipboard 模块**（preload 暴露）：
      `navigator.clipboard.readText()` 在 Electron 里需要 clipboard-read 权限、
      默认被拒绝 → 原来写进 catch 就静默 return，用户看到的就是
      「右键点粘贴/复制完全没反应」（用户 2026-10-27 反馈）。
   浏览器里没有 eliaDesktop，回退到 navigator.clipboard。 */
type DesktopClipboard = { readText: () => string; writeText: (t: string) => void }
function desktopClipboard(): DesktopClipboard | undefined {
  return (window as unknown as { eliaDesktop?: { clipboard?: DesktopClipboard } }).eliaDesktop?.clipboard
}

/** 读剪贴板文本；失败返回 null（调用方要给出反馈，不能静默） */
async function readClipboardText(): Promise<string | null> {
  const dc = desktopClipboard()
  if (dc) {
    try { return dc.readText() || '' } catch { return null }
  }
  try { return await navigator.clipboard.readText() } catch { return null }
}

/** 写剪贴板；返回是否成功 */
async function writeClipboardText(text: string): Promise<boolean> {
  const dc = desktopClipboard()
  if (dc) {
    try { dc.writeText(text); return true } catch { return false }
  }
  try { await navigator.clipboard.writeText(text); return true } catch { return false }
}

/** 复制/剪切：没有选中就置灰（和所有编辑器一致）。 */
function hasSelection(el: HTMLElement): boolean {
  const ta = el as HTMLTextAreaElement
  if (typeof ta.selectionStart === 'number') {
    return ta.selectionStart !== ta.selectionEnd
  }
  const sel = window.getSelection()
  return !!(sel && !sel.isCollapsed && el.contains(sel.anchorNode))
}

/* ── 统一的「选区读写」─────────────────────────────────────────────
   ⚠️ 必须同时支持 textarea 和 contenteditable（Sidebar 的输入区就是后者）：
      对 contenteditable 用 `ta.value.slice()` / `ta.setRangeText()` 会直接抛异常
      （value 是 undefined）→ 右键菜单点了完全没反应（用户 2026-10-27 反馈）。
   判别方式：有 `selectionStart` 数值的是 textarea/input，否则走 Selection API。 */
function isTextField(el: HTMLElement): boolean {
  const ta = el as HTMLTextAreaElement
  return typeof ta.selectionStart === 'number' && typeof ta.value === 'string'
}

/** 取当前选中的文本 */
function selectedText(el: HTMLElement): string {
  if (isTextField(el)) {
    const ta = el as HTMLTextAreaElement
    return ta.value.slice(ta.selectionStart ?? 0, ta.selectionEnd ?? 0)
  }
  return window.getSelection()?.toString() ?? ''
}

/* ⚠️⚠️ **React 受控输入框必须用原生 setter 写值**
   画布里的文本节点是 `<textarea value={text} onChange={...}>`（受控组件）。
   直接 `ta.value = ...` 或 `ta.setRangeText()` 只改了 DOM，**React 的 value tracker
   检测不到**（它记着上一次的值，发现被外部改过就认作"没变化"）→
   onChange 不触发 → state 没更新 → 下次重渲染又把 DOM 覆盖回旧值
   → 用户看到的就是「右键粘贴完全没反应」（用户 2026-10-28 反馈）。
   解法：调用原型链上的原生 value setter 绕过 tracker，再手动 dispatch 'input'。 */
function setNativeValue(el: HTMLTextAreaElement | HTMLInputElement, value: string) {
  const proto = el instanceof HTMLTextAreaElement
    ? HTMLTextAreaElement.prototype
    : HTMLInputElement.prototype
  const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set
  if (setter) setter.call(el, value)
  else el.value = value
}

/** 用 text 替换当前选区（光标停在插入内容之后） */
function replaceSelection(el: HTMLElement, text: string): void {
  if (isTextField(el)) {
    const ta = el as HTMLTextAreaElement
    const s = ta.selectionStart ?? 0
    const e = ta.selectionEnd ?? 0
    const next = ta.value.slice(0, s) + text + ta.value.slice(e)
    setNativeValue(ta, next)                       // ← 绕过 React tracker
    // 光标落在插入内容之后
    try { ta.setSelectionRange(s + text.length, s + text.length) } catch { /* ignore */ }
  } else {
    const sel = window.getSelection()
    if (sel && sel.rangeCount) {
      const r = sel.getRangeAt(0)
      r.deleteContents()
      if (text) r.insertNode(document.createTextNode(text))
      r.collapse(false)
      sel.removeAllRanges(); sel.addRange(r)
    } else {
      el.textContent = (el.textContent || '') + text
    }
  }
  el.dispatchEvent(new Event('input', { bubbles: true }))
}

function isEditable(t: EventTarget | null): t is HTMLElement {
  const el = t as HTMLElement | null
  if (!el) return false
  return el.tagName === 'TEXTAREA' || el.tagName === 'INPUT' || el.isContentEditable === true
}

/** 在应用根部挂一次即可：`<EditContextMenuHost />` */
export default function EditContextMenuHost() {
  const [menu, setMenu] = useState<{ pos: Pos; el: HTMLElement } | null>(null)
  /* ⚠️ 「复制/剪切」的置灰取决于**当前有没有选中**，而选中状态不是 React state。
     原来它只在渲染时算一次 → 用户先点「全选」，菜单不关也不重渲染，
     「复制」还是灰的、点不动（用户 2026-10-27：「无法全选/复制」）。
     这里加一个计数器，全选后 bump 一下强制重算。 */
  const [, bump] = useState(0)
  /** 操作失败提示（不能静默：用户点完必须知道成没成功）*/
  const [err, setErr] = useState<string | null>(null)
  /** ⚠️ 操作反馈（用户 2026-10-18：「复制/剪切/粘贴/全选，应该给我一个响应确定复制成功」）：
   *  这四个动作**绝不能静默** —— 用户点完完全不知道成没成功。 */
  const ref = useRef<HTMLDivElement | null>(null)
  // ⚠️ 用户 2026-10-19：复制/剪切/粘贴/全选**一律静默**，不显示任何反馈条。

  const close = useCallback(() => setMenu(null), [])

  useEffect(() => {
    const onCtx = (e: MouseEvent) => {
      /* ⚠️ 只拦输入控件；其它区域照常走各自的右键菜单（画布 / 节点）。 */
      if (!isEditable(e.target)) return
      e.preventDefault()
      e.stopPropagation()
      setErr(null)
      setMenu({ pos: { x: e.clientX, y: e.clientY }, el: e.target as HTMLElement })
    }
    const onDown = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) close()
    }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close() }
    /* 捕获阶段：必须比 React Flow 的节点层处理更早拿到事件 */
    document.addEventListener('contextmenu', onCtx, true)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('contextmenu', onCtx, true)
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', close)
    }
  }, [close])

  const exec = async (cmd: 'copy' | 'cut' | 'paste' | 'all') => {
    const cur = menu
    if (!cur) return
    const el = cur.el
    /* ⚠️⚠️ **不要在这里 close()**（用户 2026-10-18：要求每个动作都有反馈）。
     *   原来开头就 `close()` → 菜单消失 → 反馈条跟着一起没了 →
     *   用户点了「复制」什么都看不到（实测：全选/粘贴生效但菜单秒关、反馈=None）。
     * ✅ 现在：**执行完并显示反馈后**再关菜单（末尾 setTimeout 里 close），
     *    让用户能看清「✓ 已复制 12 个字符」再消失。
     *    （全选例外：它后面常接点「复制」，所以额外保留菜单更久，见下面。）
     */
    el.focus()
    if (cmd === 'all') {
      const ta = el as HTMLTextAreaElement
      if (typeof ta.select === 'function') ta.select()
      else {
        const r = document.createRange()
        r.selectNodeContents(el)
        const s = window.getSelection()
        s?.removeAllRanges(); s?.addRange(r)
      }
      /* ⚠️ 全选**不关菜单**、也不把焦点还给画布：
       *   用户全选的意图常常是紧接着点「复制」，菜单留着才点得到。
       *   （之前这里直接 return，菜单还在，但没提示 → 用户不知道全选是否成功。）
       *   ⚠️ 再 focus 一下：某些浏览器里 select() 之后焦点会丢，
       *   后续「复制」就会因为"没有选中"而失败。 */
      el.focus()
      bump((x) => x + 1)                            // ← 让「复制/剪切」立刻变成可点
      return
    }
    if (cmd === 'paste') {
      /* ⚠️ 没有选中就整段替换（常见编辑器行为）。
         读剪贴板走 navigator.clipboard —— 只在**用户手势内**被允许。 */
      const txt = await readClipboardText()
      if (txt === null) { setErr('读不到系统剪贴板'); return }   // ← 不静默
      if (!txt) { close(); return }                            // 剪贴板是空的
      replaceSelection(el, txt)                                 // textarea / contenteditable 都支持
      /* ⚠️⚠️ 用户 2026-10-21：「节点里右键粘贴后直接结束，不要一直显示」。
         这条分支原来**直接 return**，既没关菜单也没反馈 ——
         粘贴其实已经生效了，但菜单一直挂在画面上，看着像卡住。
         ✅ 粘贴完立刻收菜单（和其它动作保持一致）。 */
      close()
      return
    }

    /* copy / cut：⚠️ **不要再用 `document.execCommand`**（用户 2026-10-18 要求反馈）。
     *   它在新版浏览器里常被静默忽略、也没有任何提示，用户完全不知道有没有成功。
     * ✅ 改成显式读「选中的文字」→ 写进系统剪贴板 → **明确告诉用户结果**。
     *   cut 还要把选中的部分从输入框里删掉（并派发 input 事件让 React 感知）。 */
    if (!hasSelection(el)) {
      close()
      return
    }
    const picked = selectedText(el)
    if (!picked) { close(); return }
    if (!(await writeClipboardText(picked))) {
      setErr('写不进系统剪贴板')
      return
    }
    if (cmd === 'cut') replaceSelection(el, '')
    // 显示 1.2s 反馈后再关菜单（复制后用户常常还要继续操作）
    /* ⚠️ 立即关菜单（用户 2026-10-19：「直接关没必要等待」）——
       反馈条已经删了，再多留 1.2 秒只是让人以为卡住了。 */
    close()
  }

  const row = (label: string, kbd: string, cmd: 'copy' | 'cut' | 'paste' | 'all',
               disabled = false) => (
    <button key={cmd} disabled={disabled}
            /* ⚠️⚠️ **mousedown 必须 preventDefault**（用户 2026-10-28 反馈：
               「点击复制粘贴菜单按钮后自动取消编辑」）。
               不阻止的话，按下按钮会让 textarea **blur** → 节点组件监听到失焦
               → 退出编辑态 → 编辑框被卸载 → 后面的 exec 拿到的是已脱离文档的元素
               → 用户看到「点了没反应、还退出了编辑」。
               项目里的格式工具栏（.et-btn）一直是这么写的，这里漏了。 */
            onMouseDown={(e) => { e.preventDefault(); e.stopPropagation() }}
            onClick={() => { if (!disabled) void exec(cmd) }}
            className={`flex w-full items-center gap-6 px-3.5 py-2 text-left text-[13px] transition ${
              disabled
                ? 'cursor-not-allowed text-[var(--c-fg-5)]'
                : 'text-[var(--c-fg)] hover:bg-[var(--c-hover)]'}`}>
      <span>{label}</span>
      <span className="ml-auto text-[11.5px] text-[var(--c-fg-5)]">{kbd}</span>
    </button>
  )

  if (!menu) return null
  return createPortal(
    <div ref={ref}
         /* ⚠️ `edit-ctx-menu` 这个 class 是给 `useCloseEditOnOutside` 的**放行清单**用的：
            菜单 portal 在 body 上，不加就被判成「点节点外部」→ 一点就退出编辑态
            （用户 2026-10-28：「点击复制粘贴菜单按钮后自动返回取消编辑」）。 */
         className="edit-ctx-menu fixed z-[90] w-[196px] overflow-hidden rounded-xl border border-[var(--c-border)] bg-[var(--c-surface)] py-1 shadow-2xl"
         style={{
           /* 贴边时收回来，别让菜单被推出屏幕 */
           left: Math.min(menu.pos.x, Math.max(8, window.innerWidth - 204)),
           /* 菜单会因反馈条变高 → 上边距留够，别被推出屏幕 */
           top: Math.min(menu.pos.y, Math.max(8, window.innerHeight - 220)),
         }}
         /* 容器整体也不让焦点转移：点菜单右侧空白区域同样不该让输入框失焦 */
         onMouseDown={(e) => { e.preventDefault(); e.stopPropagation() }}>
      {/* 失败提示：读/写剪贴板被拒时明确告诉用户，不要静默 */}
      {err && (
        <div className="mx-2 mb-1 rounded-md bg-[var(--c-danger,#5a1f1f)]/20 px-2 py-1 text-[11.5px] text-[var(--c-danger,#ff8a8a)]">
          {err}
        </div>
      )}
      {row('复制', 'Ctrl+C', 'copy', !hasSelection(menu.el))}
      {row('剪切', 'Ctrl+X', 'cut', !hasSelection(menu.el))}
      {row('粘贴', 'Ctrl+V', 'paste')}
      <div className="my-1 h-px bg-[var(--c-border)]" />
      {row('全选', 'Ctrl+A', 'all')}
    </div>,
    document.body,
  )
}
