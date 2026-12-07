@echo off
rem Run this yourself (double-click). It makes the cat and panda start when you sign in.
cd /d "%~dp0"
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v JarvisCat /t REG_SZ /d "\"%~dp0.venv\Scripts\pythonw.exe\" \"%~dp0pets.py\"" /f
if errorlevel 1 goto :fail
echo.
echo Saved. This is what Windows will run at sign-in:
reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v JarvisCat
echo.
echo Starting the cat and panda now...
call run.bat
pause
exit /b 0
:fail
echo Could not save the startup entry. Send this message to Claude.
pause
exit /b 1
