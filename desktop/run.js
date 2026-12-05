// 桌面端启动器
//
// 为什么要它：某些环境（CI / 某些 CLI 宿主）会预设 `ELECTRON_RUN_AS_NODE=1`，
// 这个变量会让 Electron **退化成纯 Node**（`require('electron')` 拿到的是二进制路径字符串，
// 拿不到 app/BrowserWindow）→ 主进程直接崩。
// 这里先把这个变量清掉再拉起 electron。
const { spawn } = require('child_process')
const path = require('path')
const fs = require('fs')

delete process.env.ELECTRON_RUN_AS_NODE
// WorkBuddy 的 CLI 会注入 NODE_OPTIONS 的语言 shim，Electron 内部也会加载它，
// 可能干扰 electron 自身的 node 初始化 —— 一并清掉更干净。
if (process.env.NODE_OPTIONS && process.env.NODE_OPTIONS.includes('shim')) {
  delete process.env.NODE_OPTIONS
}

const electronPath = require('electron')   // npm 包导出的是二进制路径
const args = process.argv.slice(2)
console.log('[EliaTV] 启动：', electronPath, [...args, __dirname].join(' '))
// ⚠️ Electron 的命令行开关必须放在**应用路径之前**：
//    `electron . --remote-debugging-port=9333` 里那个 flag 会被当成「传给应用的参数」，
//    开关根本不会生效（调试端口起不来）。所以顺序是 [开关..., 应用路径]。
// ⚠️ 应用路径要给 **desktop 目录本身**（它的 package.json 里 "main": "electron/main.js"）。
//    给 desktop/electron 那个子目录的话，electron 找不到 package.json，主脚本不会执行。
const child = spawn(electronPath, [...args, __dirname], {
  stdio: 'inherit',
  env: process.env,
})
child.on('exit', (code) => process.exit(code ?? 0))
