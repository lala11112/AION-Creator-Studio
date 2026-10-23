@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer is required.
  pause
  exit /b 1
)
if not exist .runtime mkdir .runtime
if not exist .venv\Scripts\python.exe python -m venv .venv
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
cd web
where npm.cmd >nul 2>nul
if errorlevel 1 (
  echo Node.js with npm is required to build the interface.
  pause
  exit /b 1
)
call npm.cmd ci
if errorlevel 1 exit /b 1
call npm.cmd run build
if errorlevel 1 exit /b 1
echo Setup complete. Run start.cmd to open Creator Studio.
pause
endlocal
