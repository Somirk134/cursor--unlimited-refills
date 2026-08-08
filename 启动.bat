@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "PYW="

where pythonw >nul 2>&1 && (
    set "PYW=pythonw"
    goto :launch
)

for %%V in (313 312 311 310 39 38) do (
    if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\pythonw.exe" (
        set "PYW=%LOCALAPPDATA%\Programs\Python\Python%%V\pythonw.exe"
        goto :launch
    )
)

for %%V in (313 312 311 310) do (
    if exist "%ProgramFiles%\Python%%V\pythonw.exe" (
        set "PYW=%ProgramFiles%\Python%%V\pythonw.exe"
        goto :launch
    )
)

where py >nul 2>&1 && (
    for /f "delims=" %%i in ('py -3 -c "import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))" 2^>nul') do (
        if exist "%%i" (
            set "PYW=%%i"
            goto :launch
        )
    )
)

echo [ERROR] Python not found.
echo Install Python 3 and run: pip install -r src\requirements.txt
echo Or double-click run.pyw
echo For errors, run debug-start.bat
pause
exit /b 1

:launch
start "" "!PYW!" "%~dp0run.py"
exit /b 0
