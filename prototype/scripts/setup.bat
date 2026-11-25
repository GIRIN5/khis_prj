@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."

if not exist .venv (
  echo [1/3] Creating Python virtual env .venv ...
  py -3 -m venv .venv 2>nul || python -m venv .venv
)
if not exist .venv\Scripts\python.exe (
  echo [ERROR] Python not found. Install Python 3.10+ first.
  pause
  exit /b 1
)

echo [2/3] Installing packages ...
.venv\Scripts\python -m pip install -q --upgrade pip
.venv\Scripts\python -m pip install -q -r requirements.txt

if not exist .env (
  copy .env.example .env >nul
  echo.
  echo [!] .env file created. Enter your PostgreSQL password, save, close Notepad, then run setup.bat again.
  notepad .env
  pause
  exit /b 0
)

echo [3/3] Creating databases and synthetic data ...
.venv\Scripts\python -m prototype.setup.setup_db %*
pause
