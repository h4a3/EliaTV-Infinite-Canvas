<#
  cmd 闪退排查 / 修复：AutoRun 开关
  背景：HKCU\Software\Microsoft\Command Processor\AutoRun 被设为 fastfetch(终端美化)
        的 init_cmd.cmd，cmd 每次启动都会先执行它；若该链路异常，cmd 会"一闪而过"。

  用法（默认 dry-run，不动任何东西）：
     powershell -ExecutionPolicy Bypass -File .\cmd-autorun-fix.ps1
     powershell -ExecutionPolicy Bypass -File .\cmd-autorun-fix.ps1 -Apply     # 清除 AutoRun（先备份）
     powershell -ExecutionPolicy Bypass -File .\cmd-autorun-fix.ps1 -Restore   # 从备份恢复

  设计约定：
   - 写入/读取使用同一个注册表路径对象，避免"假失败"
   - 任何改动前先备份原值；改动后立即读回复核
#>
param(
  [switch]$Apply,
  [switch]$Restore
)

$ErrorActionPreference = 'Stop'
$KeyPath = 'HKCU:\Software\Microsoft\Command Processor'   # 写入与校验同源
$ValName = 'AutoRun'
$BackupFile = Join-Path $PSScriptRoot 'autorun_backup.txt'

function Read-AutoRun {
  if (-not (Test-Path $KeyPath)) { return $null }
  $p = Get-ItemProperty -Path $KeyPath -Name $ValName -ErrorAction SilentlyContinue
  if ($null -eq $p) { return $null }
  return $p.$ValName
}

function Show-Current([string]$tag) {
  $v = Read-AutoRun
  if ($null -eq $v) { Write-Host "  [$tag] AutoRun = <不存在>" }
  else { Write-Host "  [$tag] AutoRun = `"$v`"" }
}

Write-Host "=============================================="
Write-Host " cmd AutoRun 排查 / 修复"
Write-Host " 注册表路径: $KeyPath"
Write-Host "=============================================="

if ($Restore) {
  if (-not (Test-Path $BackupFile)) {
    Write-Host "!! 找不到备份文件: $BackupFile" ; exit 1
  }
  $saved = (Get-Content $BackupFile -Raw -Encoding UTF8).Trim()
  Write-Host "将恢复为备份值: `"$saved`""
  if (-not (Test-Path $KeyPath)) { New-Item -Path $KeyPath -Force | Out-Null }
  Set-ItemProperty -Path $KeyPath -Name $ValName -Value $saved -Type String
  Write-Host "已写入，开始读回复核..."
  Show-Current '校验'
  $chk = Read-AutoRun
  if ($chk -eq $saved) { Write-Host "OK 恢复成功" } else { Write-Host "FAIL 恢复未生效（读回值不一致）" }
  exit 0
}

Write-Host "`n[1] 当前状态"
Show-Current '现状'

if (-not $Apply) {
  Write-Host @"

[2] DRY-RUN（未做任何修改）
    若确认是 AutoRun 导致 cmd 闪退，执行：
        powershell -ExecutionPolicy Bypass -File "$($MyInvocation.MyCommand.Name)" -Apply
    该动作会：
        - 把当前 AutoRun 原值备份到 $BackupFile
        - 删除 AutoRun 值（cmd 恢复为"原生无美化启动"）
    想改回来：
        powershell -ExecutionPolicy Bypass -File "$($MyInvocation.MyCommand.Name)" -Restore

    先做 30 秒判定（无需管理员）：
        Win+R → 输入   cmd /d   回车
        · 正常打开  -> 100% 是这条 fastfetch AutoRun 的问题
        · 仍闪退    -> 不是它，继续查 MyDockFinder / 主题(UltraUXThemePatcher)
"@
  exit 0
}

# --- Apply ---
$old = Read-AutoRun
if ($null -eq $old) {
  Write-Host "`n[2] AutoRun 本就不存在，无需修改。"
  exit 0
}
Set-Content -Path $BackupFile -Value $old -Encoding UTF8 -NoNewline
Write-Host "`n[2] 已备份原值 -> $BackupFile"
Write-Host "     备份内容 = `"$old`""

Set-ItemProperty -Path $KeyPath -Name $ValName -Value '' -Type String
# 更彻底：直接移除该值
Remove-ItemProperty -Path $KeyPath -Name $ValName -ErrorAction SilentlyContinue

Write-Host "`n[3] 读回复核"
Show-Current '校验'
$after = Read-AutoRun
if ($null -eq $after -or $after -eq '') {
  Write-Host "OK 已清除 AutoRun，cmd 将按原生行为启动。请再双击 cmd 验证。"
} else {
  Write-Host "FAIL 未清除成功（读回仍有值），可尝试手工在 regedit 中删除该值。"
}
