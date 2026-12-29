@echo off
title VisionAuth - attendance portal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto :nosetup
set VISIONAUTH_SKIP_TORCH=1
rem Only this PC can open the portal. To allow other devices use: set HOST=0.0.0.0
set HOST=127.0.0.1
set PORT=8000
echo When it says "starting server", open http://localhost:%PORT%
".venv\Scripts\python.exe" run.py
pause
exit /b
:nosetup
echo Run requirement.bat first.
pause
exit /b 1
