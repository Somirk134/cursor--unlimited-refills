@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "PY="

where python >nul 2>&1 && (
    set "PY=python"
    goto :deps
)

for %%V in (313 312 311 310) do (
    if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
        set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
        goto :deps
    )
)

where py >nul 2>&1 && (
    set "PY=py -3"
    goto :deps
)

echo [ERROR] 未找到 Python，请先安装 Python 3.10+ 并加入 PATH。
pause
exit /b 1

:deps
echo Using: !PY!
echo.
echo [1/4] 生成应用图标...
if not exist assets\app.ico (
    !PY! assets\generate_icon.py
    if errorlevel 1 (
        echo [ERROR] 图标生成失败。
        pause
        exit /b 1
    )
)

echo.
echo [2/4] 安装/更新依赖...
!PY! -m pip install -r src\requirements.txt pyinstaller --upgrade
if errorlevel 1 (
    echo [ERROR] 依赖安装失败。
    pause
    exit /b 1
)

echo.
echo [3/4] 开始打包（目录版 exe）...
!PY! -m PyInstaller build.spec --noconfirm --clean
if errorlevel 1 (
    echo [ERROR] 打包失败。
    pause
    exit /b 1
)

echo.
echo [4/4] 完成。
echo 输出目录: dist\CursorPoolAssistant\
echo 启动文件: dist\CursorPoolAssistant\CursorPoolAssistant.exe
echo.
echo 提示: 首次运行会在 exe 同目录创建 data\ 存放本地配置与账号库。
pause
exit /b 0
