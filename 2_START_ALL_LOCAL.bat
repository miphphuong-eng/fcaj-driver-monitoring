@echo off
title FCAJ - Start Local Backend & Frontend
cd /d "%~dp0"

echo ============================================================
echo   LAUNCHING FCAJ DRIVER MONITORING (LOCAL EDGE + AWS SYNC)
echo ============================================================
echo.

echo [1/2] Starting FastAPI AI Backend on http://127.0.0.1:8000 ...
start "FCAJ AI Backend (Port 8000)" cmd /k "cd /d "%~dp0" && run_backend.bat"

echo [2/2] Starting React Web Frontend on http://localhost:5173 ...
start "FCAJ Web Frontend (Port 5173)" cmd /k "cd /d "%~dp0fcaj-driver-monitoring" && npm run dev"

timeout /t 4 >nul
start http://localhost:5173
