@echo off
rem ==========================================================================
rem  FAMSEC diagnostic launcher (Windows)
rem  Runs FAMSEC.exe (or the exe given as the first argument), then collects:
rem    * exit code (decimal + hex; 0xC0000005 = native access violation)
rem    * FAMSEC_startup.log  (flushed per-stage checkpoints + every DLL loaded)
rem    * FAMSEC_crash.log    (Python traceback, if any)
rem    * Event Viewer "Application Error" entries (exact faulting DLL name)
rem    * Code Integrity (WDAC / HVCI) block events
rem    * System MSVC runtime + GPU driver versions
rem  Everything is also saved to FAMSEC_diagnostics.txt for e-mailing.
rem ==========================================================================
setlocal EnableExtensions
set "HERE=%~dp0"
cd /d "%HERE%"
title FAMSEC diagnostics
set "FAMSEC_DEBUG=1"

set "TARGET=FAMSEC.exe"
if not "%~1"=="" set "TARGET=%~1"

set "REPORT=%HERE%FAMSEC_diagnostics.txt"
(echo.) > "%REPORT%" 2>nul || set "REPORT=%TEMP%\FAMSEC_diagnostics.txt"

echo Launching %TARGET% (diagnostic mode)...
echo Close the FAMSEC window when you are done (or wait if it exits by itself).
"%HERE%%TARGET%"
set "RC=%ERRORLEVEL%"

call :report > "%REPORT%" 2>&1
type "%REPORT%"
echo.
echo ==========================================================================
echo  Full report saved to:
echo    %REPORT%
echo  Please e-mail that file to the FAMSEC developers.
if not "%RC%"=="0" if exist "%HERE%FAMSEC_Lite.exe" (
    echo.
    echo  FAMSEC_Lite.exe [no Qt] is in this folder and can generate the
    echo  formula Excel workbooks right now.
)
echo ==========================================================================
pause
exit /b %RC%


:report
echo ===== FAMSEC diagnostic report =====
echo Date:   %DATE% %TIME%
echo Folder: %HERE%
echo Target: %TARGET%
cmd /c exit %RC%
echo Exit code: %RC%  [hex 0x%=ExitCode%]
if /i "%=ExitCode%"=="C0000005" echo   = STATUS_ACCESS_VIOLATION: native crash inside a DLL. The last "BEGIN" line below is the failing stage, the "Faulting module name" in the Event Viewer section is the exact DLL.
ver
echo.
echo ===== FAMSEC_startup.log =====
call :typefirst FAMSEC_startup.log
echo.
echo ===== FAMSEC_crash.log =====
call :typefirst FAMSEC_crash.log
echo.
echo ===== Event Viewer: last 3 "Application Error" crashes =====
wevtutil qe Application /c:3 /rd:true /f:text /q:"*[System[Provider[@Name='Application Error']]]"
echo.
echo ===== Event Viewer: last 3 Application log entries (unfiltered) =====
wevtutil qe Application /c:3 /rd:true /f:text
echo.
echo ===== Code Integrity / WDAC block events (last 5) =====
wevtutil qe Microsoft-Windows-CodeIntegrity/Operational /c:5 /rd:true /f:text /q:"*[System[(EventID=3033 or EventID=3063 or EventID=3076 or EventID=3077)]]"
echo.
echo ===== System MSVC runtime and GPU driver =====
powershell -NoProfile -Command "foreach ($n in 'msvcp140.dll','vcruntime140.dll') { $p = Join-Path $env:WINDIR ('System32\' + $n); if (Test-Path $p) { '{0}  {1}' -f $p, (Get-Item $p).VersionInfo.FileVersion } }; Get-CimInstance Win32_VideoController | Format-List Name,DriverVersion,DriverDate"
exit /b 0


:typefirst
for %%D in ("%HERE%" "%LOCALAPPDATA%\FAMSEC\" "%USERPROFILE%\.famsec\" "%TEMP%\") do (
    if exist "%%~D%~1" (
        echo [%%~D%~1]
        type "%%~D%~1"
        exit /b 0
    )
)
echo (not found)
exit /b 0
