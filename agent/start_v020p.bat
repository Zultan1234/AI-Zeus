@echo off
rem AI Zeus Curator prototype V020P - stage P3b (shadow): WATCHES ONLY. Nothing is sent to the game.
rem The model only returns decisions; they are shown as what Zeus WOULD do.
rem The API key lives ONLY in this file (copied from start_v020.bat). Never put it anywhere else.
rem It refuses to start while another AI Zeus agent (e.g. Agent_V020) is running.
cd /d "%~dp0"
title AI Zeus V020P Curator (P3b shadow - watch only)
set "DEEPSEEK_API_KEY="
python start_curator.py %*
pause
