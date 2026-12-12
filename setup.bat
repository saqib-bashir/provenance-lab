@echo off
setlocal
cd /d "%~dp0"
python --version >nul 2>&1
if errorlevel 1 (
  echo Install 64-bit Python 3.11 or newer and enable Add Python to PATH.
  pause
  exit /b 1
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 (
  echo Python 3.11 or newer is required.
  pause
  exit /b 1
)
python -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m ensurepip --upgrade
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements-lock.txt
if errorlevel 1 goto failed
where ffmpeg >nul 2>&1
if errorlevel 1 echo Video operations need FFmpeg and ffprobe on PATH. Image operations are ready.
echo Setup complete. Open start.bat.
pause
exit /b 0
:failed
echo Setup failed. Read the error above, then retry setup.bat.
pause
exit /b 1
