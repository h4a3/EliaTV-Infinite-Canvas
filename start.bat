@echo off
chcp 65001 >nul
title AI 无限画布工作流
cd /d "%~dp0"

echo ============================================
echo   AI 无限画布工作流（豆包 + DeepSeek + 画布）
echo ============================================
echo.

echo 启动中...
echo - 豆包 hub 未运行时将由工作台自动拉起
echo - 浏览器将自动打开 http://127.0.0.1:8100
echo - 关闭本窗口即退出服务；数据保存在 data\ 目录，不会丢失
echo.

start "" http://127.0.0.1:8100
.venv\Scripts\python.exe -m backend.app
pause
