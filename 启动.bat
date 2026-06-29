@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONPATH=%CD%
echo [A_data] starting GUI...
if not exist ".venv\Scripts\python.exe" (
  echo [A_data] creating venv...
  python -m venv .venv
  call .venv\Scripts\pip install -r requirements.txt
)
call .venv\Scripts\activate.bat
python -m gui
if errorlevel 1 pause
