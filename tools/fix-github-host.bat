@echo off
setlocal

:: ============================================================
::  GitHub Direct Connect Fix (EliaTV)
::  Usage: right-click this file -> Run as administrator
:: ============================================================

title GitHub Direct Connect Fix

net session >nul 2>&1
if %errorLevel% neq 0 (
    echo.
    echo  [!] Administrator privileges required.
    echo      Close this window, then RIGHT-CLICK this file
    echo      and choose "Run as administrator".
    echo.
    pause
    exit /b
)

set "HOSTS=%windir%\System32\drivers\etc\hosts"
set "TARGET_IP=140.82.114.3"

:menu
cls
echo ============================================
echo   GitHub Direct Connect Fix
echo ============================================
echo.
echo  Current github entries in hosts:
findstr /C:"github.com" "%HOSTS%" >nul 2>&1
if errorlevel 1 (
    echo    [none]
) else (
    findstr /C:"github.com" "%HOSTS%" 2>nul
)
echo.
echo   1. Apply  ^(add direct IP^)
echo   2. Undo   ^(remove direct IP^)
echo   3. Test   ^(check if GitHub reachable^)
echo   0. Exit
echo.
set /p choice=Select [1/2/3/0] :
if "%choice%"=="1" goto apply
if "%choice%"=="2" goto undo
if "%choice%"=="3" goto test
if "%choice%"=="0" exit /b
goto menu

:apply
echo.
echo [1/3] Backing up hosts ...
copy /Y "%HOSTS%" "%HOSTS%.bak" >nul 2>&1
if not exist "%HOSTS%.bak" (
    echo    [X] Backup failed - are you running as administrator?
    pause & goto menu
)
echo    OK -^> hosts.bak

echo.
echo [2/3] Writing entry ...
findstr /C:"%TARGET_IP% github.com" "%HOSTS%" >nul 2>&1
if not errorlevel 1 (
    echo    Already present, skipped
) else (
    >>"%HOSTS%" echo.
    >>"%HOSTS%" echo # GitHub direct for EliaTV - delete this line and the next to undo
    >>"%HOSTS%" echo %TARGET_IP% github.com
    :: NOTE: verify by reading back, NOT by errorlevel.
    :: echo is a cmd builtin and does NOT reset errorlevel,
    :: so "if errorlevel 1" here would inherit findstr's result
    :: and report a false failure (that bug bit us once).
    findstr /C:"%TARGET_IP% github.com" "%HOSTS%" >nul 2>&1
    if errorlevel 1 (
        echo    [X] Verify failed - entry not found after write
    ) else (
        echo    OK -^> %TARGET_IP% github.com
    )
)

echo.
echo [3/3] Flushing DNS ...
ipconfig /flushdns >nul 2>&1
echo    Done
echo.
echo ============================================
echo   Reopen your browser and visit https://github.com
echo   If still blocked, wait 1 minute or try another IP.
echo ============================================
pause
goto menu

:undo
echo.
copy /Y "%HOSTS%" "%HOSTS%.bak" >nul 2>&1
echo Removing direct entries ...
findstr /V /C:"%TARGET_IP% github.com" /C:"# GitHub direct for EliaTV" "%HOSTS%" > "%TEMP%\hosts_new.tmp" 2>nul
copy /Y "%TEMP%\hosts_new.tmp" "%HOSTS%" >nul 2>&1
del /Q "%TEMP%\hosts_new.tmp" 2>nul
if errorlevel 1 (
    echo    [X] Remove failed
) else (
    echo    OK - undone
)
ipconfig /flushdns >nul 2>&1
pause
goto menu

:test
echo.
echo Testing ^(up to 10s each^)...
curl -s -m 10 -o nul -w "  github.com      HTTP %%{http_code}\n" https://github.com
curl -s -m 10 -o nul -w "  api.github.com  HTTP %%{http_code}\n" https://api.github.com
echo.
echo  HTTP 200 = reachable, 000 = blocked
pause
goto menu
