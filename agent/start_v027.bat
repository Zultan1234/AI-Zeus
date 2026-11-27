@echo off
title AI Zeus V027
cd /d "%~dp0"
rem ==== API keys: kept ONLY in this file. Leave a line as it is if you do not use that service. ====
rem Main key (DeepSeek) - required
set "DEEPSEEK_API_KEY="
rem Optional: OpenRouter key - for roles you set to "provider": "openrouter" in config.json
set "OPENROUTER_API_KEY="
rem Optional: a separate key for code generation (skill builder), e.g. Claude.
rem   CODER_PROVIDER = anthropic ^| openrouter ^| deepseek     CODER_MODEL = the model name of that provider
set "CODER_API_KEY="
set "CODER_PROVIDER=anthropic"
set "CODER_MODEL="
echo Start this BEFORE Arma: it installs the aizeus DLL in the Arma 3 folder. BattlEye OFF, old @AIZeus mod unticked.
python -m pip install -q mss pillow >nul 2>&1
rem ==== start (above-normal priority so Windows does not slow the agent while Arma has focus) ====
start "" /b /wait /abovenormal python zeus_v027.py %*
pause
