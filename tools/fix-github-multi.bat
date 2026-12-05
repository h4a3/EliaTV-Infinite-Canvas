@echo off
setlocal enabledelayedexpansion

:: ============================================================
::  GitHub Auto Connect Fix (EliaTV)  v3
::  Right-click -> Run as administrator
::
::  v3 changes:
::    No longer writes only ONE IP. Measured: at the same moment,
::    different GitHub IPs have random reachability, so this scans
::    and writes ALL reachable ones. Windows tries them in order,
::    falling through on timeout - much higher success rate.
:: ============================================================

title GitHub Auto Connect Fix v3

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

set "IPS=20.205.243.166 140.82.113.4 140.82.114.4 140.82.116.4 140.82.112.3 20.200.245.247 20.27.177.113 4.237.22.38 4.208.26.197 140.82.113.3 140.82.121.4 20.201.28.151"

echo.
echo ============================================
echo   GitHub Auto Connect Fix v3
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
set "GOOD="
set /a COUNT=0
for %%I in (%IPS%) do (
    if !COUNT! lss 5 (
        curl -s -m 3 --noproxy "*" --resolve github.com:443:%%I -o nul -w "" https://github.com >nul 2>&1
        if !errorlevel! equ 0 (
            echo    OK -^> %%I
            set "GOOD=!GOOD! %%I"
            set /a COUNT+=1
        ) else (
            echo    -- %%I unreachable
        )
    )
)
if "%GOOD%"=="" (
    echo.
    echo    [X] No reachable IP right now. Try again in a minute.
    pause & exit /b
)
echo.
echo    Collected %COUNT% usable IP(s).

echo.
echo [3/4] Writing entries ...
:: remove old github lines first
findstr /V /C:"github.com" /C:"# GitHub direct" "%HOSTS%" > "%TEMP%\gh_hosts.tmp" 2>nul
copy /Y "%TEMP%\gh_hosts.tmp" "%HOSTS%" >nul 2>&1
del /Q "%TEMP%\gh_hosts.tmp" 2>nul
:: write all reachable IPs (multiple lines for one domain = try in order)
>>"%HOSTS%" echo.
>>"%HOSTS%" echo # GitHub direct for EliaTV (multiple IPs, tried in order)
for %%I in (%GOOD%) do (
    >>"%HOSTS%" echo %%I github.com
)

echo.
echo [4/4] Verifying ...
set /a FOUND=0
for %%I in (%GOOD%) do (
    findstr /C:"%%I github.com" "%HOSTS%" >nul 2>&1
    if !errorlevel! equ 0 set /a FOUND+=1
)
echo    Written %FOUND% / %COUNT% entries
if %FOUND% equ 0 (
    echo    [X] Verify FAILED
    pause & exit /b
)
ipconfig /flushdns >nul 2>&1

echo.
echo ============================================
echo   DONE - %FOUND% IP(s) in hosts
echo.
echo   Reopen your browser and visit:
echo     https://github.com
echo ============================================
echo.
echo   If some sites still fail later, run this file
echo   again - it re-scans and refreshes the list.
echo.
pause
