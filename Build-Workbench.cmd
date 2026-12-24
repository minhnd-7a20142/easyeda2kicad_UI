@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller==6.22.3
if errorlevel 1 exit /b 1
powershell.exe -NoProfile -File workbench\prepare.ps1
if errorlevel 1 exit /b 1
cd workbench
..\.venv\Scripts\python.exe -m PyInstaller --noconfirm --windowed --onefile --name EasyEDA2Altium-1.0.3-Workbench-D --paths .. --paths ..\src --add-binary "WebView2Loader.dll;." --collect-all altium_monkey --collect-all freetype --collect-all wn_geometer --add-data "ui;ui" --add-data "templates;templates" --add-data "categories.json;." --distpath ..\release overlay.py
