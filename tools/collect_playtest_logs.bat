@echo off
rem Collects the logs of your last AI Zeus session into one zip on your Desktop.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0collect_playtest_logs.ps1"
pause
