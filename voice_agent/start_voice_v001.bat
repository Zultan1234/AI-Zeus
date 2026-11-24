@echo off
title Voice Agent V001
cd /d "%~dp0"
rem The DeepSeek key is read from the AI Zeus start .bat at run time (config.json key_files) - nothing to paste here.
python -c "import numpy, scipy, imageio_ffmpeg" >nul 2>&1 || (echo Installing numpy, scipy and ffmpeg once... & python -m pip install -q numpy scipy imageio-ffmpeg)
python voice_agent_v001.py
pause
