/**
 * EliaTV logo（内联 SVG）
 *
 * 为什么是内联而不是 <img src="*.svg">：
 *   外部 SVG 读不到页面的 CSS 变量，底板色写死就永远和主题/界面不搭。
 *   内联后底板可以用 var(--c-subtle) / var(--c-border)，
 *   **跟着项目主题走**（用户 2026-10-25：「LOGO 背景色做成和项目相符合的背景色」）。
 *
 * 设计：∞（无限画布）+ ▶（视频），灰白单色。
 */
export default function EliaLogo({
  size = 26,
  className = '',
  tint = 'surface',
}: {
  size?: number
  className?: string
  /** 底板取哪个色：
   *  · 'surface' —— 面板色（侧栏里用，比侧栏背景略亮，能看出是「一块图标」）
   *  · 'canvas'  —— 画布底色（画布左上角胶囊里用，跟着画布外观走）
   *  · 'none'    —— 不画底板（纯图形） */
  tint?: 'surface' | 'canvas' | 'none'
}) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 512 512"
      style={{ display: 'block', flexShrink: 0 }}
      aria-label="EliaTV"
    >
      {/* 圆角底板（用户 2026-10-25：「背景加一个圆角符合 EliaTV 的配色」）。
          颜色由 tint 决定：画布里的胶囊用 --c-app（画布底色）→ 贴合画布外观；
          侧栏里用 --c-surface → 比侧栏略亮一档，能看出是块图标。 */}
      {tint !== 'none' && (
        <>
          <rect x="0" y="0" width="512" height="512" rx="112"
                fill={tint === 'canvas' ? 'var(--c-app, #141414)' : 'var(--c-surface, #2b2b2b)'} />
          <rect x="2.5" y="2.5" width="507" height="507" rx="109.5"
                fill="none" stroke="var(--c-border-strong, #2f2f2f)" strokeWidth="5" />
        </>
      )}

      {/* ⚠️ 不画底板时（tint='none'）要把 ∞ 放大到**撑满画布**：
          ∞ 本身只占 512 画布的中间约 53%（x 120~392），
          去掉底板后如果按原尺寸渲染，视觉上会突然"缩小一圈"
          （用户 2026-11-07：既要去掉背景色、又要"调整大一些"）。
          scale 1.62 = 512 / 306（图形含描边的实际宽度），水平刚好撑满、垂直居中。 */}
      <g transform={tint === 'none' ? 'translate(256 256) scale(1.62) translate(-256 -256)' : undefined}>
        {/* ∞：四段半圆首尾相接，描边跟随主题文字色（浅色主题下也看得清） */}
        <path
          d="M120 256 A 68 68 0 1 1 256 256 A 68 68 0 1 1 392 256 A 68 68 0 1 1 256 256 A 68 68 0 1 1 120 256"
          fill="none" stroke="var(--c-fg, #e9eef5)" strokeWidth="34" strokeLinecap="round"
        />
        {/* 播放三角：实心，跟随描边色 */}
        <path d="M332 226 L332 286 L376 256 Z" fill="var(--c-fg, #e9eef5)" />
      </g>
    </svg>
  )
}
