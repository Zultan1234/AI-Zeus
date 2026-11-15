@echo off
rem Checks the prototype's settings and looks for other running AI Zeus agents. Touches nothing.
cd /d "%~dp0"
python start_curator.py --check
pause
