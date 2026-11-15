@echo off
rem Tests of the Curator prototype only (stage P0). The copied V020 tests are run by run_tests.bat.
cd /d "%~dp0"
python -W ignore -m unittest tests.test_curator_p0 -v
pause
