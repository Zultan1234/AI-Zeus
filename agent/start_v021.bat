@echo off
rem AI Zeus V021 (WP0-WP8): watches, decides and ACTS at the level its in-game self-test licenses (max_level in zeus21.json).
rem Levels: 0 watch, 1 link, 2 speak and direct existing groups, 3 create and populate. /acting shows the level.
rem The API key lives ONLY in this file. Never put it anywhere else.
rem It refuses to start while another AI Zeus agent (Agent_V020, Agent_V020P, another V021) is running.
cd /d "%~dp0"
title AI Zeus V021 (WP8 - acts at the licensed level)
set "DEEPSEEK_API_KEY="
python start_zeus.py %*
pause
