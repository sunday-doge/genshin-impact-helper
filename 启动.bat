@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHON=pythonw"
if exist ".venv\Scripts\pythonw.exe" set "PYTHON=.venv\Scripts\pythonw.exe"
start "" "%PYTHON%" -m app --port 8787 --no-browser
powershell -NoProfile -Command "Start-Sleep -Seconds 3" >nul 2>nul
start "" "http://127.0.0.1:8787/"
