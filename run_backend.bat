@echo off
title FCAJ Driver Monitoring - Backend Server
cd /d "%~dp0"
set PYTHONPATH=%~dp0

echo ====================================================
echo  FCAJ DRIVER MONITORING - BACKEND SERVER
echo ====================================================
echo.
echo Freeing port 8000 if in use...
powershell -Command "Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }"

echo Starting FastAPI Uvicorn Server on http://127.0.0.1:8000...
echo (Keep this black window OPEN while using the website)
echo.
if exist ".venv-final\Scripts\python.exe" (
    ".venv-final\Scripts\python.exe" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
) else (
    python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
)
pause
