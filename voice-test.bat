@echo off
rem Checks that Jarvis can hear you. Records 5 seconds, shows what it heard, saves nothing.
cd /d "%~dp0"
set HF_HUB_DISABLE_SYMLINKS_WARNING=1
set OPENBLAS_NUM_THREADS=2
set OMP_NUM_THREADS=2
.venv\Scripts\python.exe -W ignore ears.py --check
echo.
pause
