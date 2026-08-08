@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "PY="

where python >nul 2>&1 && (
    set "PY=python"
    goto :run
)

for %%V in (313 312 311 310 39 38) do (
    if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
        set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
        goto :run
    )
)

where py >nul 2>&1 && (
    set "PY=py -3"
    goto :run
)

echo [ERROR] 未找到 Python。
pause
exit /b 1

:run
echo 使用解释器: !PY!
echo 启动中（此窗口会显示报错信息）...
echo.
!PY! "%~dp0run.py"
echo.
echo 程序已退出，退出码: %ERRORLEVEL%
if exist "tools\pool_tester\data\startup_error.log" (
    echo.
    echo --- startup_error.log ---
    type "tools\pool_tester\data\startup_error.log"
)
pause
