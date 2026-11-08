@echo off
title AI Zeus V020 - starting in the background
cd /d "%~dp0"
rem The API keys are read from start_v011.bat in this folder (nothing to set here).
where pythonw >nul 2>&1
if %errorlevel%==0 (
  start "" /abovenormal pythonw zeus_v020.py --background %*
) else (
  start "AI Zeus V020 (background)" /min /abovenormal python zeus_v020.py --background %*
)
echo.
echo AI Zeus V020 is now running in the background - no window, nothing to keep in front.
echo.
echo   Type orders / see what it does : zeus_console.bat
echo   Stop it                        : stop_v020.bat
echo   In game                        : @zeus ^<order^>, side chat = HQ, global = Zeus
echo   Problems                       : logs\crash.log and logs\console_*.log
echo.
timeout /t 6 >nul
