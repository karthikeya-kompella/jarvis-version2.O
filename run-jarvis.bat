@echo off
rem Starts Jarvis by hand. Once running, Ctrl+Alt+J opens it from anywhere.
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo Run setup.bat first.
  pause
  exit /b 1
)
start "" .venv\Scripts\pythonw.exe jarvis.py %*
