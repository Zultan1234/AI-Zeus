@echo off
rem STEP 0.5 SMOKE TEST - sends ONE move order to group E2 (hand-run, asks YES before sending).
rem Needs: the V020P mission running, players far from E2, no other AI Zeus agent running.
rem The watcher (start_v020p.bat) may run at the same time; it will record and flag this order.
rem   smoke_move_e2.bat                      -> one move order to E2 (300 m toward Kalithea)
rem   smoke_move_e2.bat --resend-same-id ID  -> the same order again with the SAME id (must not run twice)
rem   smoke_move_e2.bat --status ID          -> only ask the mission what happened to ID
cd /d "%~dp0"
title AI Zeus V020P - hand-run smoke test (sends ONE order)
python -m handrun.smoke_move %*
pause
