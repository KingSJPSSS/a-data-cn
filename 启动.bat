@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PWSH=%ProgramFiles%\PowerShell\7\pwsh.exe"
if exist "%PWSH%" goto run_pwsh
goto run_py

:run_pwsh
"%PWSH%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0launcher.ps1"
if errorlevel 1 pause
exit /b %errorlevel%

:run_py
set PYTHONIOENCODING=utf-8
set PYTHONPATH=%~dp0
if not exist ".venv\Scripts\python.exe" python -m venv .venv
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m gui
if errorlevel 1 pause
exit /b 0

:fail
echo pip install failed, delete .venv folder and retry
pause
exit /b 1
