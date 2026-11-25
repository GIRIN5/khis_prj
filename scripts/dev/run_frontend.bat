@echo off
chcp 65001 >nul
cd /d "%~dp0..\..\frontend"
where npm >nul 2>nul || (echo [ERROR] Node.js not found. Install Node.js LTS from https://nodejs.org & pause & exit /b 1)
if not exist node_modules (
  echo Installing frontend packages ...
  call npm install
)
echo Frontend: http://127.0.0.1:5173   (stop: Ctrl+C)
call npm run dev
pause
