@echo off
setlocal
cd /d "%~dp0"
python -m hardware_git_manager.app
if errorlevel 1 pause
