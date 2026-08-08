@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0..\.."

set "PYW="
where pythonw >nul 2>&1 && set "PYW=pythonw" && goto :launch
for %%V in (313 312 311 310) do (
    if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\pythonw.exe" (
        set "PYW=%LOCALAPPDATA%\Programs\Python\Python%%V\pythonw.exe"
        goto :launch
    )
)
echo [ERROR] 未找到 Python，请使用根目录 启动.bat
pause
exit /b 1

:launch
start "" "!PYW!" "%~dp0..\..\run.py"
exit /b 0
