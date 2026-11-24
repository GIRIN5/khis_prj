@echo off
chcp 65001 >nul
echo Stopping HDP windows (backend, agents, frontend) ...
for %%T in ("HDP Backend" "Agent PNU" "Agent KNU" "Agent CNU" "HDP Frontend") do (
  taskkill /fi "WINDOWTITLE eq %%~T*" /t /f >nul 2>nul
)
echo Done.
timeout /t 2 /nobreak >nul
