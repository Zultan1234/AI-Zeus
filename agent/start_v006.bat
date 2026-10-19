@echo off
title AI Zeus V006
cd /d "%~dp0"
rem ---- DeepSeek API key: kept ONLY in this file (the agent reads nothing outside this folder) ----
set "DEEPSEEK_API_KEY=PASTE-YOUR-KEY-HERE"
python zeus_v006.py %*
pause
