@echo off
setlocal
cd /d "%~dp0" || goto fail
if exist ".venv\Scripts\python.exe" goto dependencies
py -3.12 -c "import sys; sys.exit(sys.version_info[:2] != (3,12) or sys.maxsize <= 2**32)" >nul 2>&1
if errorlevel 1 goto pythonpath
py -3.12 -m venv .venv || goto fail
goto dependencies
:pythonpath
python -c "import sys; sys.exit(sys.version_info[:2] != (3,12) or sys.maxsize <= 2**32)" >nul 2>&1
if errorlevel 1 (
    echo This is the source package. Use YuiSub.exe in the portable ZIP for offline startup.
    echo To run from source, install 64-bit Python 3.12 for Windows and try again.
    goto fail
)
python -m venv .venv || goto fail
:dependencies
".venv\Scripts\python.exe" -c "from importlib.metadata import version; from pathlib import Path; pairs=[line.split('==') for line in Path('requirements.txt').read_text().splitlines() if line.strip()]; exit_code=int(any(version(k)!=v for k,v in pairs)); raise SystemExit(exit_code)" >nul 2>&1
if not errorlevel 1 goto launch
echo Installing YuiSub dependencies in .venv ...
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt || goto fail
:launch
".venv\Scripts\python.exe" run.py || goto fail
exit /b 0
:fail
echo YuiSub could not start. Please check the messages above.
pause
exit /b 1
