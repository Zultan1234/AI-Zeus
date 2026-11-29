@echo off
title Voice Agent V004 (AI Zeus TeamSpeak voice)
cd /d "%~dp0"
rem Keys: DeepSeek is read from the AI Zeus start .bat, ElevenLabs from ..\KEY.txt - nothing to paste here.
python -c "import numpy, scipy, imageio_ffmpeg, sounddevice" >nul 2>&1 || (echo Installing numpy, scipy, ffmpeg and sounddevice once... & python -m pip install -q numpy scipy imageio-ffmpeg sounddevice)
python voice_agent_v004.py
pause
