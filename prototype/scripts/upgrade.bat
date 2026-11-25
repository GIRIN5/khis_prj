@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
if not exist .venv\Scripts\python.exe (echo [ERROR] Run setup.bat first. & pause & exit /b 1)
echo Upgrading database (PubMed, applications and hospital data are kept) ...
.venv\Scripts\python -m prototype.setup.upgrade
pause
