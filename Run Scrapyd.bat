@echo off
setlocal
title Scrapyd - The Euro Project
pushd "%~dp0connectors" || exit /b 1
if not exist "..\data\scrapyd\inbox" mkdir "..\data\scrapyd\inbox"
echo Put authorized HTML directory files in data\scrapyd\inbox.
echo Keep this window open while using Scrapyd. Press Ctrl+C to stop.
"..\.venv\Scripts\python.exe" -m scrapyd
if errorlevel 1 pause
popd
