@echo off
title AI Zeus V030
cd /d "%~dp0"
rem ==== API keys: read from ..\keys.local.bat (copy keys.example.bat and fill it in). Nothing is stored here. ====
if exist "%~dp0..\keys.local.bat" call "%~dp0..\keys.local.bat"
if not defined DEEPSEEK_API_KEY (
  echo No DeepSeek key found. Copy keys.example.bat to keys.local.bat in the repository root and paste your key.
  pause
  exit /b 1
)
echo Start this BEFORE Arma: it installs the aizeus DLL in the Arma 3 folder. BattlEye OFF, old @AIZeus mod unticked.
python -m pip install -q mss pillow >nul 2>&1
rem ==== start (above-normal priority so Windows does not slow the agent while Arma has focus) ====
start "" /b /wait /abovenormal python zeus_v030.py %*
pause
