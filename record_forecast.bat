@echo off
rem Saves today's REAL weather forecast for every trip into fixtures\recorded.
rem The demo (and the hosted site, if the weather service is busy) then uses it.
cd /d "%~dp0"
title High Stakes: record forecast
if not exist ".venv\Scripts\python.exe" (
  echo Run start_demo.bat once first, so everything is installed.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\record_fixtures.py
echo.
echo Done. You can close this window.
pause
