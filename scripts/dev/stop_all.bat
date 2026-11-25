@echo off
chcp 65001 >nul
echo Stopping HDP windows (backend, frontend, agents) ...
for %%T in ("HDP Backend" "HDP Frontend" "Agent PNU" "Agent KNU" "Agent CNU") do (
  taskkill /fi "WINDOWTITLE eq %%~T*" /t /f >nul 2>nul
)
echo Done.
timeout /t 2 /nobreak >nul
