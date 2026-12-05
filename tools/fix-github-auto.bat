@echo off
setlocal enabledelayedexpansion

:: ============================================================
::  GitHub Auto Connect Fix (EliaTV)  v2
::  Right-click -> Run as administrator
::
::  Why v2: GitHub rotates its IPs. A hard-coded IP eventually
::  dies and the page still won't open. This version scans a
::  candidate list, picks the FIRST reachable one, and writes it.
:: ============================================================

title GitHub Auto Connect Fix v2

net session >nul 2>&1
if %errorLevel% neq 0 (
    echo.
    echo  [!] Administrator required.
    echo      Right-click this file -^> Run as administrator.
    echo.
    pause
    exit /b
)

set "HOSTS=%windir%\System32\drivers\etc\hosts"

set "IPS=20.205.243.166 140.82.113.4 140.82.113.3 140.82.114.4 140.82.116.4 20.27.177.113 4.237.22.38 4.208.26.197 20.200.245.247 140.82.112.3"

echo.
echo ============================================
echo   GitHub Auto Connect Fix v2
echo ============================================
echo.
echo [1/4] Backing up hosts ...
copy /Y "%HOSTS%" "%HOSTS%.bak" >nul 2>&1
if not exist "%HOSTS%.bak" (
    echo    [X] Backup failed
    pause & exit /b
)
echo    OK -^> hosts.bak

echo.
echo [2/4] Scanning reachable GitHub IPs ...
set "GOOD_IP="
for %%I in (%IPS%) do (
    if not defined GOOD_IP (
        curl -s -m 4 --noproxy "*" --resolve github.com:443:%%I -o nul -w "" https://github.com >nul 2>&1
        if !errorlevel! equ 0 (
            set "GOOD_IP=%%I"
            echo    OK -^> %%I
        ) else (
            echo    -- %%I unreachable
        )
    )
)
if not defined GOOD_IP (
    echo.
    echo    [X] No reachable IP found right now.
    echo        Try again later, or use a proxy.
    pause & exit /b
)

echo.
echo [3/4] Writing entry %GOOD_IP% ...
findstr /V /C:"github.com" /C:"# GitHub direct" "%HOSTS%" > "%TEMP%\gh_hosts.tmp" 2>nul
copy /Y "%TEMP%\gh_hosts.tmp" "%HOSTS%" >nul 2>&1
del /Q "%TEMP%\gh_hosts.tmp" 2>nul
>>"%HOSTS%" echo.
>>"%HOSTS%" echo # GitHub direct for EliaTV - delete this line and the next to undo
>>"%HOSTS%" echo %GOOD_IP% github.com

echo.
echo [4/4] Verifying ...
findstr /C:"%GOOD_IP% github.com" "%HOSTS%" >nul 2>&1
if errorlevel 1 (
    echo    [X] Verify FAILED - entry not found
    pause & exit /b
)
echo    Entry present. Flushing DNS ...
ipconfig /flushdns >nul 2>&1

echo.
echo ============================================
echo   DONE
echo   IP in use: %GOOD_IP%
echo.
echo   Now reopen your browser and visit:
echo     https://github.com
echo ============================================
echo.
echo   If it fails later, just run this file again -
echo   it picks a fresh working IP automatically.
echo.
pause
