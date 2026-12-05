// 弹层定位：把面板贴到锚点按钮**正上方**，并保证整块落在视口内。
//
// 这段逻辑原在 ModelPickerPanel 里，Skill / 附件面板要一模一样的行为，所以抽出来共用。
//
// ⚠️ 三个坑，都踩过，别改回去：
//
// 1) **必须 portal 到 body**。AI 对话栏那个 `<aside>` 上有 `transform: scale(...)`
//    （Dock 开合动画）。CSS 规定：**祖先只要有 transform，fixed 的定位参照系
//    就从视口变成那个祖先**。不 portal 的话，JS 算出的视口坐标会再叠加一次
//    aside 的位置 —— 面板整块飞到屏幕外（实测 left 算 1230、实际渲染在 2001），
//    表现就是「面板彻底丢失」。
//
// 2) **左右必须 JS 算**。对话栏贴着屏幕右缘，写死 `left:100%` 会溢出视口。
//    而且**命中测试照样能过**，所以只断言 `querySelector` 找得到是测不出来的 ——
//    必须断言 **rect 落在视口内**。
//
// 3) ⚠️⚠️ **垂直方向用 CSS `bottom`，不要用 JS 算 `top`**（用户 2026-10-18
//    「展开过程会抖动再停止」，这一条是根因）。详见下面 place() 里的说明。
import { useLayoutEffect, useState, type RefObject } from 'react'

/** 面板相对锚点按钮的展开方向：
 *  · 'top'    面板在按钮**上方**（默认，原有行为：用 CSS bottom 锚定）
 *  · 'bottom' 面板在按钮**下方**
 *  · 'right'  面板在按钮**右侧**
 *  · 'left'   面板在按钮**左侧** */
export type PanelSide = 'top' | 'bottom' | 'left' | 'right'

export interface PanelPos {
  /** 面板左缘（视口坐标） */
  left: number
  /** 面板**下边缘**距视口底部的距离（side='top' 时用 CSS `bottom` 锚定，不算 top）。 */
  bottom?: number
  /** 面板**上边缘**（side='bottom'/'left'/'right' 时用；左右方向配 translateY(-50%) 垂直居中）。 */
  top?: number
  /** 面板**右边缘**距视口右边的距离（side='left' 时用）。 */
  right?: number
  /** 面板最大高度；超出则内部滚动 */
  maxH: number
  /** 尖角相对**面板左缘**的 x 偏移（side='top'/'bottom' 时用）。 */
  tipX?: number
  /** 尖角相对**面板上缘**的 y 偏移（side='left'/'right' 时用）。 */
  tipY?: number
  /** 实际展开方向（调用方据此放尖角、决定对齐方式） */
  side: PanelSide
}

/**
 * 返回面板应放的 left / bottom / maxH；还没量到锚点时返回 null（调用方先隐藏）。
 *
 * @param anchorRef 锚点按钮
 * @param width 面板宽（必须与实际渲染宽度一致，见下方说明）
 */
export function useAnchoredPanelPos(
  anchorRef: RefObject<HTMLElement | null>,
  width = 334,
  /** 'anchor' = 面板中心对准按钮（默认）；'center' = 面板在**视口里居中**。
   *  'center' 时左右留白相等，用返回的 tipX 让尖角继续指向按钮。 */
  align: 'anchor' | 'center' = 'anchor',
  /** 展开方向（默认 'top' = 面板在按钮上方，与历史行为一致）。
   *  dock 栏放在左/右/上时，弹层要跟着换方向。 */
  side: PanelSide = 'top',
): PanelPos | null {
  const [pos, setPos] = useState<PanelPos | null>(null)
  useLayoutEffect(() => {
    const place = () => {
      const b = anchorRef.current?.getBoundingClientRect()
      if (!b || b.width === 0) return
      const W = width
      const GAP = 8      // 面板与按钮的间距
      const M = 8        // 离视口边缘的最小留白

      /* ── 左右：优先让面板中心线对准按钮中心线（用户 2026-10-18：
         「展开的位置应该出现在按钮的正上方」）。
         之前是对齐按钮左缘，而按钮才 28px 宽、面板 240~460px 宽，
         整块歪到一边去，不像「从按钮里弹出来的」。 */
      /* ⚠️⚠️ 宽度**永远不能超过视口**（判据：面板 rect 完全落在视口内）。
         快捷键面板要 1900px，但常见屏只有 1440/1600 → 写死会右侧溢出 308px。
         这个 hook 拿不到面板元素、量不到实际渲染宽度，所以在**计算侧**就按视口夹一次；
         调用方也用 `min(1900px, 100vw-16px)` 渲染，两边一致。*/
      const realW = Math.min(W, window.innerWidth - M * 2)
      const btnCenterX = b.left + b.width / 2
      let left: number
      if (align === 'center') {
        /* 'center'：面板在**视口里居中** → 左右留白严格相等。
           ⚠️ 1400 宽的面板 + 底部按钮不在视口正中时，「以按钮为中心」和
              「左右留白相等」不可兼得（实测差 196px）—— 用户选了对称，
              改用返回的 tipX 让**尖角继续指向按钮**。 */
        left = (window.innerWidth - realW) / 2
        if (left + realW > window.innerWidth - M) left = window.innerWidth - realW - M
        if (left < M) left = M
      } else {
        left = btnCenterX - realW / 2
        // 右边超出 → 向左收，只收到「刚好不越界」为止。
        // ⚠️ 不要改成 `b.right - W`：那样面板会整块甩到按钮左边，离中心线更远。
        if (left + realW > window.innerWidth - M) left = window.innerWidth - realW - M
        if (left < M) left = M
      }

      /* ── 垂直：用 CSS `bottom` 锚定，让浏览器自己算 top。
       *
       * ⚠️⚠️⚠️ 这里**绝不能**改成 JS 算 `top = 按钮顶 - 面板高`。
       * 那一版踩了 5 个坑，全是「JS 必须知道面板有多高」的连带问题：
       *   ① 用 maxH 算：maxH 固定 600、内容矮的面板飘到屏幕上方（差 494px）；
       *   ② 用 el.offsetHeight：那是**被 max-height 限过**的可见高度 →
       *      自反馈循环，面板高度与 top 逐帧漂移（实测 353→600、top 540→33）；
       *   ③ 改用列表 scrollHeight：模型面板有**两个** .mp-list，漏一个就不对；
       *   ④ 改用「临时解除 maxHeight 再量」：量的一瞬间面板全高，**盖住锚点按钮**；
       *   ⑤ 加「布局完成闸门」：判据与 maxH 互相依赖 → 死锁，卡在 308 不动。
       *
       * ✅ `bottom` 锚定后，浏览器负责算 top：
       *   · 底边永远精确贴住按钮上沿，**内容怎么变都不会动**；
       *   · 面板向上生长，不需要 JS 知道自己的高度；
       *   · 异步内容加载完，面板只是变高、底边不动 → **零抖动**；
       *   · max-height 只限制「最多长多高」，不参与定位，不会污染任何测量。
       * ⚠️ 代价：统一放上方（对话栏固定在底部，上方空间总是够的）。
       *    上方不够时由 max-height 让内部滚动。 */
      const spaceAbove = b.top - GAP - M
      const maxH = Math.max(160, Math.min(window.innerHeight * 0.76, 600, spaceAbove))

      /* ── 展开方向（用户 2026-10-22：dock 栏可放左/右/上/下，弹层跟着换方向）。
       * ⚠️ **绝不用 JS 算面板高度**（见上面那段注释的 5 个坑）：
       *    · 'top'    → 用 CSS `bottom` 锚定（历史行为，面板向上生长）
       *    · 'bottom' → 用 CSS `top` 锚定（面板向下生长）
       *    · 'right'  → 用 CSS `left` 锚定 + translateY(-50%) 垂直居中
       *    · 'left'   → 用 CSS `right` 锚定 + translateY(-50%) 垂直居中
       *  三种都不需要知道面板多高 → 不会有自反馈循环。 */
      if (side === 'top') {
        setPos({
          left: Math.round(left),
          bottom: Math.round(window.innerHeight - (b.top - GAP)),
          maxH: Math.round(maxH),
          tipX: Math.round(btnCenterX - left),
          side,
        })
        return
      }
      if (side === 'bottom') {
        const l = Math.min(Math.max(btnCenterX - realW / 2, M), window.innerWidth - realW - M)
        setPos({
          left: Math.round(l),
          top: Math.round(b.bottom + GAP),
          maxH: Math.round(maxH),
          tipX: Math.round(btnCenterX - l),
          side,
        })
        return
      }
      if (side === 'right') {
        const l = Math.min(b.right + GAP, window.innerWidth - realW - M)
        setPos({
          left: Math.round(Math.max(l, M)),
          top: Math.round(b.top + b.height / 2),   // 配 translateY(-50%)
          maxH: Math.round(maxH),
          tipY: Math.round(b.top + b.height / 2),
          side,
        })
        return
      }
      // side === 'left'
      setPos({
        left: Math.round(M),
        right: Math.round(window.innerWidth - (b.left - GAP)),
        top: Math.round(b.top + b.height / 2),     // 配 translateY(-50%)
        maxH: Math.round(maxH),
        tipY: Math.round(b.top + b.height / 2),
        side,
      })
    }

    place()
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true)
    // 消息区高度变化会挪动按钮的位置，盯一下
    const ro = new ResizeObserver(place)
    if (anchorRef.current) ro.observe(anchorRef.current)
    /* ⚠️⚠️ **画布缩放/平移也要让面板跟上**（2026-10-25 修）。
       画布缩放**既不触发 window resize、也不触发 scroll** → 面板会留在原地，
       和锚点（节点里的 composer）对不上（实测差 102px）。
       React Flow 把视口变换写在 `.react-flow__viewport` 的 **inline style** 里
       → 用 MutationObserver 盯它的 style 属性即可（只在真的缩放/平移时触发）。
       ⚠️ 节点自身被拖动时视口 style 不变 → 那种情况交给下面 1s 的兜底定时器。 */
    const mo = new MutationObserver(place)
    const vp = anchorRef.current?.closest('.react-flow__viewport')
    if (vp) mo.observe(vp, { attributes: true, attributeFilter: ['style'] })
    const t = setInterval(place, 1000)   // 兜底：按钮挪了但尺寸没变时也能跟上
    return () => {
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', place, true)
      ro.disconnect()
      mo.disconnect()
      clearInterval(t)
    }
  }, [anchorRef, width, align, side])
  return pos
}