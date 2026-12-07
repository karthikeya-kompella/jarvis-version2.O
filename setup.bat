@echo off
cd /d "%~dp0"
py -3.11 -m venv .venv || goto :fail
.venv\Scripts\python -m pip install -r requirements.txt || goto :fail
if not exist .env copy .env.example .env >nul
echo Setup done. Put your OpenRouter key in .env, then double-click enable-startup.bat
notepad .env
pause
exit /b 0
:fail
echo Setup failed. Copy the error above.
pause
exit /b 1
