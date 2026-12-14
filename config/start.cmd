@echo off
setlocal
if exist "%~dp0..\.venv\Scripts\python.exe" (
    "%~dp0..\.venv\Scripts\python.exe" -X utf8 "%~dp0start.py"
    goto done
)
py -3.12 -V >nul 2>&1
if not errorlevel 1 (
    py -3.12 "%~dp0start.py"
    goto done
)
python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 (
    echo Install 64-bit Python 3.12 with the Python launcher or add Python to PATH, then retry.
    pause
    exit /b 1
)
python "%~dp0start.py"

:done
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
