@echo off
setlocal
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe launch.py %*
  if errorlevel 1 pause
  exit /b
)
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer is required. Install Python and enable Add to PATH.
  pause
  exit /b 1
)
python launch.py %*
if errorlevel 1 pause
endlocal
