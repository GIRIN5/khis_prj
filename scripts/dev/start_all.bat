@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
title HDP start_all
if not exist .venv\Scripts\python.exe (echo [ERROR] .venv not found - see docs\개발환경_구성_명세서.md & pause & exit /b 1)

echo [0/3] Checking database and AI keys ...
.venv\Scripts\python -m scripts.dev.preflight
if errorlevel 1 (pause & exit /b 1)

echo [1/3] Backend API  : http://127.0.0.1:8000/docs
start "HDP Backend" cmd /k ".venv\Scripts\python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload"
echo       waiting for backend ...
set /a N=0
:WAIT
set /a N+=1
.venv\Scripts\python -c "import httpx,sys; sys.exit(0 if httpx.get(http://127.0.0.1:8000/readyz,timeout=2).status_code==200 else 1)" >nul 2>nul
if not errorlevel 1 goto UP
if %N% GEQ 30 (echo       backend is slow to start - continuing anyway. Check the "HDP Backend" window. & goto UP)
timeout /t 1 /nobreak >nul
goto WAIT

:UP
echo [2/3] Frontend     : http://127.0.0.1:5173
start "HDP Frontend" cmd /k scripts\dev\run_frontend.bat

echo [3/3] Opening browser ...
set /a N=0
:WAITFE
set /a N+=1
.venv\Scripts\python -c "import httpx,sys; sys.exit(0 if httpx.get(http://127.0.0.1:5173,timeout=2).status_code==200 else 1)" >nul 2>nul
if not errorlevel 1 goto OPEN
if %N% GEQ 90 goto OPEN
timeout /t 1 /nobreak >nul
goto WAITFE

:OPEN
start "" http://127.0.0.1:5173
echo.
echo All started (2 windows). To stop: scripts\dev\stop_all.bat
echo Hospital agents (2nd/3rd phase demo): prototype\scripts\run_agents.bat
timeout /t 5 /nobreak >nul
