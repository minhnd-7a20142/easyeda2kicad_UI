@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Chua co .venv. Hay chay setup_tool.bat truoc.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py

