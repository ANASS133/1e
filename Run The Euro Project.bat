@echo off
setlocal
title The Euro Project
pushd "%~dp0" || exit /b 1
echo Starting The Euro Project...

if not exist ".venv\Scripts\python.exe" (
    echo Creating the local Python environment...
    py -3.12 -m venv .venv
    if errorlevel 1 goto failed
)

".venv\Scripts\python.exe" -m scripts.launch_local %*
if errorlevel 1 goto failed
popd
exit /b 0

:failed
echo.
echo Startup failed. See the message above and README.md for help.
pause
popd
exit /b 1
