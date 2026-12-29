@echo off
setlocal
title VisionAuth - install requirements
cd /d "%~dp0"

set "PF86=%ProgramFiles(x86)%"
set "VSWHERE=%PF86%\Microsoft Visual Studio\Installer\vswhere.exe"
set "VSSETUP=%PF86%\Microsoft Visual Studio\Installer\setup.exe"
set "VCTOOLS=Microsoft.VisualStudio.Component.VC.Tools.x86.x64"
set "WINSDK=Microsoft.VisualStudio.Component.Windows11SDK.26100"
set "WGET=--exact --source winget --accept-package-agreements --accept-source-agreements"

if not exist "requirements.txt" (
    echo requirements.txt was not found next to this file.
    goto :failed
)

echo [1/5] Checking Python 3.12...
call :findpython
if defined PY goto :python_ok
call :needwinget || goto :failed
echo Installing Python 3.12...
winget install --id Python.Python.3.12 %WGET% --silent
call :findpython
if not defined PY (
    echo Python 3.12 could not be installed. Install the 64-bit version from python.org.
    goto :failed
)
:python_ok
echo       OK

echo [2/5] Checking Microsoft C++ Build Tools...
call :checkbuild && goto :build_ok
echo       Missing. Installing now. This is several GB, so please wait.
echo       Click Yes if Windows asks for permission.
set "VSPATH="
if exist "%VSWHERE%" for /f "usebackq delims=" %%I in (`"%VSWHERE%" -latest -products * -property installationPath`) do set "VSPATH=%%I"
if not defined VSPATH goto :fresh_build

rem Visual Studio is already there, so add only the missing parts
powershell -NoProfile -Command "$a = 'modify --installPath \"{0}\" --add {1} --add {2} --passive --norestart' -f $env:VSPATH, $env:VCTOOLS, $env:WINSDK; Start-Process -FilePath $env:VSSETUP -ArgumentList $a -Verb RunAs -Wait"
goto :verify_build

:fresh_build
call :needwinget || goto :failed
winget install --id Microsoft.VisualStudio.BuildTools %WGET% --override "--wait --passive --norestart --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"

:verify_build
call :checkbuild && goto :build_ok
echo Build Tools are still not ready. Restart the PC and run this file again.
echo If it still fails, open "Visual Studio Installer" and add "Desktop development with C++".
goto :failed
:build_ok
echo       OK

echo [3/5] Checking Visual C++ Runtime...
reg query "HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64" /v Installed >nul 2>&1 && goto :runtime_ok
call :needwinget || goto :failed
winget install --id Microsoft.VCRedist.2015+.x64 %WGET% --silent
:runtime_ok
echo       OK

echo [4/5] Installing Python packages...
if not exist ".venv\Scripts\python.exe" goto :make_venv
".venv\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1 && goto :venv_ok
echo       The old .venv is broken or uses another Python. Recreating it...
rmdir /s /q ".venv"
:make_venv
"%PY%" -m venv .venv
if errorlevel 1 goto :failed
:venv_ok
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :failed

echo [5/5] Testing the main packages...
".venv\Scripts\python.exe" -c "import numpy, cv2, onnxruntime, insightface, flask"
if errorlevel 1 goto :failed

echo.
echo Done. Now run start.bat
pause
exit /b 0

:failed
echo.
echo Installation failed. Read the error above, check your internet connection and run this again.
pause
exit /b 1

rem ---------- helper routines ----------

:findpython
set "PY="
for /f "usebackq delims=" %%P in (`py -3.12 -c "import sys, struct; struct.calcsize('P') == 8 and print(sys.executable)" 2^>nul`) do set "PY=%%P"
if defined PY exit /b 0
if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set "PY=%LocalAppData%\Programs\Python\Python312\python.exe"
if not defined PY if exist "%ProgramFiles%\Python312\python.exe" set "PY=%ProgramFiles%\Python312\python.exe"
exit /b 0

:checkbuild
if not exist "%VSWHERE%" exit /b 1
set "FOUND="
for /f "usebackq delims=" %%I in (`"%VSWHERE%" -latest -products * -requires %VCTOOLS% -property installationPath`) do set "FOUND=%%I"
if not defined FOUND exit /b 1
rem The Windows SDK is needed too
for /d %%D in ("%PF86%\Windows Kits\10\Include\*") do if exist "%%D\ucrt\stdio.h" exit /b 0
exit /b 1

:needwinget
where winget >nul 2>&1 && exit /b 0
echo winget was not found. Install "App Installer" from the Microsoft Store, then run this again.
exit /b 1
