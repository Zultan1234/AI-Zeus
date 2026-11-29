@echo off
title Voice Agent V004 (AI Zeus TeamSpeak voice)
cd /d "%~dp0"
rem Keys: read from ..\keys.local.bat (DeepSeek + ElevenLabs). Copy keys.example.bat to keys.local.bat and fill it in.
if exist "%~dp0..\keys.local.bat" call "%~dp0..\keys.local.bat"
python -c "import numpy, scipy, imageio_ffmpeg, sounddevice" >nul 2>&1 || (echo Installing numpy, scipy, ffmpeg and sounddevice once... & python -m pip install -q numpy scipy imageio-ffmpeg sounddevice)
python voice_agent_v004.py
pause
