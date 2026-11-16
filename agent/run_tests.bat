@echo off
rem All offline tests [SIM]: V021's own (tests_gm) and V020's copied suite (tests). Touches neither the game nor the bridge.
rem V020's suite runs on a temporary copy with the V021 mission beside it, as its mission-file tests expect.
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
echo ===== V021 tests (tests_gm) =====
python -W ignore -m unittest discover -s tests_gm -t . -v
set GM=%ERRORLEVEL%
echo ===== V020 copied suite (tests), on a temporary copy =====
python -W ignore tests_gm\tools\run_legacy_suite.py
set V20=%ERRORLEVEL%
echo.
if "%GM%%V20%"=="00" (echo ALL TESTS PASSED) else (echo SOME TESTS FAILED - see above: tests_gm=%GM% tests=%V20%)
pause
