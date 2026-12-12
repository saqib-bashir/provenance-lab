@echo off
setlocal
cd /d "%~dp0"
set "LAB_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%LAB_PYTHON%" (
  call setup.bat
  if errorlevel 1 exit /b 1
)
"%LAB_PYTHON%" -c "import fastapi,uvicorn,multipart,PIL,c2pa" >nul 2>&1
if errorlevel 1 (
  echo Required packages are missing. Run setup.bat and retry.
  pause
  exit /b 1
)
echo Provenance Lab - opening an available local port
echo Built-in analysis is local. Keep this window open.
"%LAB_PYTHON%" app.py
if errorlevel 1 pause
