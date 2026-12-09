@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   FAMSEC Setup & Launcher (Windows)
echo ============================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment in .venv ...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if errorlevel 1 (
        echo ERROR: Python 3.11+ was not found on PATH.
        echo Please install Python from https://www.python.org/downloads/ (check "Add Python to PATH").
        pause
        exit /b 1
    )
    echo Installing FAMSEC and desktop GUI dependencies (first run takes ~1-2 min)...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\pip.exe" install ".[gui]"
    if errorlevel 1 (
        echo ERROR: Installation failed.
        pause
        exit /b 1
    )
)

echo Launching FAMSEC Desktop GUI...
".venv\Scripts\famsec-gui.exe"
if errorlevel 1 (
    echo FAMSEC exited with an error.
    pause
)
