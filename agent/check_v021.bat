@echo off
rem Checks the settings and looks for other running AI Zeus agents. Sends nothing, takes no lock, needs no key.
cd /d "%~dp0"
python start_zeus.py --check
pause
