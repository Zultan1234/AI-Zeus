@echo off
title AI Zeus V009b - starting in the background
cd /d "%~dp0"
rem The API keys are read from start_v009b.bat in this folder (nothing to set here).
where pythonw >nul 2>&1
if %errorlevel%==0 (
  start "" /abovenormal pythonw zeus_v009b.py --background %*
) else (
  start "AI Zeus V009b (background)" /min /abovenormal python zeus_v009b.py --background %*
)
echo.
echo AI Zeus V009b is now running in the background - no window, nothing to keep in front.
echo.
echo   Type orders / see what it does : zeus_console.bat
echo   Stop it                        : stop_v009b.bat
echo   In game                        : @zeus ^<order^>, side chat = HQ, global = Zeus
echo   Problems                       : logs\crash.log and logs\console_*.log
echo.
timeout /t 6 >nul
