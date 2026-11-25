@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
echo API server: http://127.0.0.1:8000/docs   (stop: Ctrl+C)
.venv\Scripts\python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
pause
