@echo off
rem Builds the report and the review list for the newest session (or a journal file given as argument).
cd /d "%~dp0"
python -m gm.console.report %*
pause
