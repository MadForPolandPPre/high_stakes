@echo off
rem High Stakes demo for Windows: double-click this file.
rem It installs what the app needs (first time only), then starts it with demo weather.
cd /d "%~dp0"
title High Stakes demo

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY if exist "%USERPROFILE%\anaconda3\python.exe" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not defined PY if exist "%USERPROFILE%\miniconda3\python.exe" set "PY=%USERPROFILE%\miniconda3\python.exe"
if not defined PY (
  echo Python was not found. Install Python 3.11 or newer from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during the install, then double-click this file again.
  pause
  exit /b 1
)

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
  echo This needs Python 3.11 or newer. You have:
  %PY% --version
  echo Install a newer Python from https://www.python.org/downloads/ and try again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Setting up High Stakes for the first time, this takes a minute...
  %PY% -m venv .venv
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Installing failed. Check your internet connection and try again.
    rmdir /s /q .venv
    pause
    exit /b 1
  )
)

set "DEMO_MODE=1"
set "HASKEY="
if exist "gemini_key.txt" set "HASKEY=1"
if exist "gemini_key.txt.txt" set "HASKEY=1"
if defined HASKEY (
  echo AI agent: on. Your Gemini key from gemini_key.txt will be used.
) else (
  echo AI agent: off. To turn it on, save your Gemini API key in a file called gemini_key.txt in this folder.
)
echo.
echo High Stakes is running with demo weather.
echo Open http://127.0.0.1:8080 in your browser.
echo Close this window to stop it.
echo.
".venv\Scripts\python.exe" web\app.py
pause
