@echo off
title FCAJ - First Time Setup (Install Python & Node Dependencies)
cd /d "%~dp0"

echo ============================================================
echo   FCAJ DRIVER MONITORING - FIRST TIME ENVIRONMENT SETUP
echo ============================================================
echo.

echo [1/3] Creating Python virtual environment (.venv)...
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
)

echo [2/3] Installing Python AI Backend requirements...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt

echo [3/3] Installing React Frontend dependencies (npm install)...
cd /d "%~dp0fcaj-driver-monitoring"
call npm install

echo.
echo ============================================================
echo   SETUP COMPLETE!
echo   Now double-click "2_START_ALL_LOCAL.bat" to launch the app!
echo ============================================================
pause
