@echo off
rem Double-click to start the DM view and the player view.
rem Gets the latest code, makes sure it's installed, then starts the app.
cd /d "%~dp0"
title DND table

net session >nul 2>&1
if %errorlevel%==0 (
  echo.
  echo  You started this as administrator. That's not needed and caused problems before.
  echo  Close this window and double-click "Start DND.bat" normally.
  echo.
  pause
  exit /b 1
)

echo Getting the latest version...
git pull
if errorlevel 1 (
  echo.
  echo  git pull failed. If it mentions local changes, ask Claude before doing anything else.
  pause
  exit /b 1
)

echo Checking the install...
py -m pip install -q -e ".[app]"
if errorlevel 1 (
  echo  The install failed. Copy the message above and ask Claude.
  pause
  exit /b 1
)

start "" http://localhost:8501
py -m dmkit.cli app --players
pause
