@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动原神助手...
python -m app --port 8787
if errorlevel 1 (
  echo.
  echo 启动失败，请确认已安装 Python 3.11+ 并加入 PATH。
  pause
)
