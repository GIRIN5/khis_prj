@echo off
chcp 65001 >nul
cd /d "%~dp0"
title HDP start_all
if not exist .venv\Scripts\python.exe (echo [ERROR] Run setup.bat first. & pause & exit /b 1)

echo [0/4] Checking database and AI keys ...
.venv\Scripts\python -m tools.preflight
set PF=%ERRORLEVEL%
if "%PF%"=="1" (pause & exit /b 1)
if "%PF%"=="2" goto ASK_RESET
if "%PF%"=="3" goto UPGRADE
goto START

:UPGRADE
echo       Upgrading database for the 2026-11 portal (existing data is kept) ...
.venv\Scripts\python -m setup.upgrade
if errorlevel 1 (echo [ERROR] Upgrade failed. & pause & exit /b 1)
goto START

:ASK_RESET
echo.
choice /c YN /m "Reinstall the database now (setup --reset)"
if errorlevel 2 (echo Canceled. Run "setup.bat --reset" later. & pause & exit /b 1)
.venv\Scripts\python -m setup.setup_db --reset
if errorlevel 1 (echo [ERROR] Reinstall failed. & pause & exit /b 1)

:START
echo [1/4] Backend API  : http://127.0.0.1:8000/docs
start "HDP Backend" cmd /k ".venv\Scripts\python -m uvicorn portal.app:app --host 127.0.0.1 --port 8000 --reload"

echo       waiting for backend ...
set /a N=0
:WAIT
set /a N+=1
.venv\Scripts\python -c "import httpx,sys; sys.exit(0 if httpx.get('http://127.0.0.1:8000/api/stats',timeout=2).status_code==200 else 1)" >nul 2>nul
if not errorlevel 1 goto UP
if %N% GEQ 30 (echo       backend is slow to start - continuing anyway. Check the "HDP Backend" window. & goto UP)
timeout /t 1 /nobreak >nul
goto WAIT

:UP
echo [2/4] Hospital agents (PNU, KNU, CNU)
start "Agent PNU" cmd /k ".venv\Scripts\python -m agent.agent --org PNU"
start "Agent KNU" cmd /k ".venv\Scripts\python -m agent.agent --org KNU"
start "Agent CNU" cmd /k ".venv\Scripts\python -m agent.agent --org CNU"

echo [3/4] Frontend     : http://127.0.0.1:5173
start "HDP Frontend" cmd /k run_frontend.bat

echo [4/4] Opening browser ...
set /a N=0
:WAITFE
set /a N+=1
.venv\Scripts\python -c "import httpx,sys; sys.exit(0 if httpx.get('http://127.0.0.1:5173',timeout=2).status_code==200 else 1)" >nul 2>nul
if not errorlevel 1 goto OPEN
if %N% GEQ 90 goto OPEN
timeout /t 1 /nobreak >nul
goto WAITFE

:OPEN
start "" http://127.0.0.1:5173
echo.
echo All started (5 windows). To stop everything: run stop_all.bat (or close the 5 windows).
timeout /t 5 /nobreak >nul
