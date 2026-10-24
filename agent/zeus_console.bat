@echo off
setlocal EnableDelayedExpansion
title AI Zeus V009b - console (type orders here)
cd /d "%~dp0"
rem Live log in a second window (safe to click / select text in: it is a separate program, the agent never waits on it)
start "AI Zeus V009b - log" powershell -NoProfile -Command "$f = Get-ChildItem logs\console_*.log | Sort-Object LastWriteTime | Select-Object -Last 1; Get-Content $f.FullName -Encoding UTF8 -Wait -Tail 40"
echo Type an order and press Enter (also /status /orders /tasks /wishlist /ambience /quit).
echo This window only passes your text on - closing it does NOT stop the AI (use stop_v009b.bat).
:loop
set "T="
set /p "T=order> "
if not defined T goto loop
>>orders_inbox.txt echo(!T!
goto loop
