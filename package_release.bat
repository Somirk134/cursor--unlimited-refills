@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "PY="

where python >nul 2>&1 && (
    set "PY=python"
    goto :run
)

for %%V in (313 312 311 310) do (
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
echo 正在生成可分发给其他用户的发布包...
echo.
!PY! scripts\package_release.py --rebuild
if errorlevel 1 (
    echo.
    echo [ERROR] 发布包生成失败。
    pause
    exit /b 1
)

echo.
echo 发布包已生成在 release\ 目录，直接把这个 zip 发给用户即可。
pause
exit /b 0
