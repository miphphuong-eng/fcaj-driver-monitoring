@echo off
title FCAJ Driver Monitoring - Frontend Web UI (Port 5173)
cd /d "%~dp0fcaj-driver-monitoring"

echo ============================================================
echo   FCAJ DRIVER MONITORING - FRONTEND WEB UI (PORT 5173)
echo ============================================================
echo.

if not exist "node_modules" (
    echo [SETUP] First run detected: Installing Frontend packages ^(npm install^)...
    call npm install
)

echo Starting React + Vite Frontend on http://localhost:5173 ...
start "" cmd /c "timeout /t 3 >nul && start http://localhost:5173"
call npm run dev
pause
