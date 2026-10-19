@echo off
cd /d "%~dp0"
python -W ignore -m unittest discover -s tests -v
pause
