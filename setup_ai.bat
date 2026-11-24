@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Installing AI tables into existing hdp_portal (safe to run again) ...
.venv\Scripts\python -m setup.setup_ai
pause
