@echo off
title AI Zeus V007
cd /d "%~dp0"
rem ---- DeepSeek API key: kept ONLY in this file (the agent reads nothing outside this folder) ----
set "DEEPSEEK_API_KEY="
python zeus_v007.py %*
pause
