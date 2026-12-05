import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // 降到 ES2015：默认 esnext 的产物含箭头函数/可选链等语法，
  // 老内核浏览器（IE 模式、旧版 Chromium）解析直接失败 → 整页白屏。
  // 本机曾出现过「无头 Chrome 正常、用户浏览器白屏」的差异，根因就在这。
  build: {
    target: 'es2015',
    cssTarget: 'chrome80',
    // ⚠️ 不清空 dist：Windows 上 dist/assets 里的旧文件常被浏览器/编辑器占用，
    //   rmSync 走回收站会失败（`[safe-delete] Some operations were aborted`），
    //   表现为「构建报 error during build，但代码其实没问题」。
    //   旧 hash 文件留着无害（index.html 只引用新 hash），vite 本就不校验。
    emptyOutDir: false,
  },
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8100' },
  },
})
