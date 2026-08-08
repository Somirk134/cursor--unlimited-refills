@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" pythonw.exe "%~dp0run.py"
if errorlevel 1 (
    echo 启动失败
    pause
)
