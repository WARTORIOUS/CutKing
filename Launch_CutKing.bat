@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "cutking.pyw" %*
    exit /b 0
)

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "cutking.pyw" %*
    exit /b %ERRORLEVEL%
)

where python >nul 2>&1
if %ERRORLEVEL%==0 (
    echo [CutKing] Warning: .venv was not found. Falling back to system python.exe.
    echo [CutKing] To set up the local virtual environment, run:
    echo   py -3.14 -m venv .venv
    echo   .venv\Scripts\pip install -r requirements.txt
    python "cutking.pyw" %*
    exit /b %ERRORLEVEL%
)

echo [CutKing] Error: Python virtual environment (.venv) was not found and python.exe is not on PATH.
echo [CutKing] To set up the environment in this folder, run:
echo   py -3.14 -m venv .venv
echo   .venv\Scripts\pip install -r requirements.txt
pause
exit /b 1
