@echo off
setlocal

echo Stopping any stale processes on ports 8000 and 5173...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do taskkill /F /T /PID %%a >nul 2>&1
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173 " ^| findstr "LISTENING"') do taskkill /F /T /PID %%a >nul 2>&1

echo Starting CreditGuard AI Backend (http://127.0.0.1:8000)...
start "CreditGuard Backend" /D "%~dp0backend" cmd /k python -m uvicorn main:app --host 127.0.0.1 --port 8000

echo Starting CreditGuard AI Frontend (http://localhost:5173)...
start "CreditGuard Frontend" /D "%~dp0frontend" cmd /k node ./node_modules/vite/bin/vite.js

echo Both servers starting! Wait 5 seconds then open http://localhost:5173
pause
