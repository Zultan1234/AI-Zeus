@echo off
rem Two small calls to the model (no game needed, nothing is sent to the game). Uses the key in start_v020p.bat.
cd /d "%~dp0"
call start_v020p.bat --model-check
