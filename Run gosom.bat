@echo off
setlocal
title gosom - The Euro Project
pushd "%~dp0" || exit /b 1
".venv\Scripts\python.exe" scripts\run_gosom.py
if errorlevel 1 pause
popd
