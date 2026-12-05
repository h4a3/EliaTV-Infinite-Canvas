# EliaTV 桌面端（Electron）

把 EliaTV 工作台包成 Windows 桌面应用：**双击图标即用，界面上没有任何命令行/控制台窗口**。

## 怎么做到「没有命令行」

| 环节 | 做法 |
|---|---|
| 后端进程 | `.venv/Scripts/pythonw.exe`（pythonw 自带无控制台）+ `spawn(..., { windowsHide: true })` |
| 后端日志 | 没有控制台可写 → 落到 `data/logs/electron-backend.log` |
| 启动闪烁 | 窗口 `show: false`，等 `ready-to-show` 再 `show()` |
| 菜单栏 | `autoHideMenuBar` + `Menu.setApplicationMenu(null)`（快捷键仍可用） |
| 后端回收 | `before-quit` 时 kill 子进程 |

## 目录与运行

```bash
cd desktop
npm install          # 装 electron + electron-builder
npm start            # 开发模式运行
npm run dist         # 打包 win x64 → desktop/release/EliaTV-1.0.0-x64.exe
```

## 关键约定

- **项目根目录定位**
  - 开发：仓库根（`desktop/../..`）
  - 打包后：`process.resourcesPath/app`（electron-builder 的 extraResources 落点）
- **数据目录**（画布/文件/数据库）
  - 默认仍用项目根 `data/`（保留用户现有数据）
  - 装到 Program Files 后项目目录只读 → 自动回退到 `app.getPath('userData')/data`
  - 后端通过环境变量 `ELIA_DATA_DIR` 接收（`backend/db.py` 支持该变量，不设时行为不变）
- **端口**：固定 `127.0.0.1:8100`。启动前先探测端口，已被占用说明后端已在跑，**直接复用不重复起**
- **单实例**：再点图标只聚焦已有窗口

## 打包内容

- `electron/` 主进程 + preload
- extraResources：`backend/`、`frontend/dist/`、`.venv/`、`assets/logo/`
- 图标：`build/icon.ico`（来自 `assets/logo/elia.ico`，灰白版 ∞ + ▶）
