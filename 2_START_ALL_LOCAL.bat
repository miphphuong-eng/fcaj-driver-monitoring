@echo off
title FCAJ - Start Local Backend and Frontend
cd /d "%~dp0"

echo ============================================================
echo   LAUNCHING FCAJ DRIVER MONITORING (LOCAL EDGE + AWS SYNC)
echo ============================================================
echo.

REM 1. Auto-install Frontend node_modules if missing on a new machine
if not exist "%~dp0fcaj-driver-monitoring\node_modules" (
    echo [SETUP] First run detected: Installing Frontend packages ^(npm install^)...
    pushd "%~dp0fcaj-driver-monitoring"
    call npm install
    popd
)

REM 2. Auto-install Python .venv if neither .venv nor .venv-final exists
if not exist "%~dp0.venv-final\Scripts\python.exe" (
    if not exist "%~dp0.venv\Scripts\python.exe" (
        echo [SETUP] First run detected: Creating Python .venv and installing requirements...
        python -m venv .venv
        "%~dp0.venv\Scripts\python.exe" -m pip install --upgrade pip
        "%~dp0.venv\Scripts\python.exe" -m pip install -r requirements.txt
    )
)

echo [1/2] Starting FastAPI AI Backend on http://127.0.0.1:8000 ...
start "FCAJ AI Backend (Port 8000)" /D "%~dp0" cmd /k call run_backend.bat

echo [2/2] Starting React Web Frontend on http://localhost:5173 ...
start "FCAJ Web Frontend (Port 5173)" /D "%~dp0fcaj-driver-monitoring" cmd /k npm run dev

timeout /t 5 >nul
start http://localhost:5173
