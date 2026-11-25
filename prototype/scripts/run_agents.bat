@echo off
chcp 65001 >nul
cd /d "%~dp0..\.."
start "Agent PNU" cmd /k ".venv\Scripts\python -m prototype.agent.agent --org PNU"
start "Agent KNU" cmd /k ".venv\Scripts\python -m prototype.agent.agent --org KNU"
start "Agent CNU" cmd /k ".venv\Scripts\python -m prototype.agent.agent --org CNU"
echo 3 agent windows started. Close a window to stop that hospital agent.
