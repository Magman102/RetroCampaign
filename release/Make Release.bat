@echo off
rem Builds release\RetroCampaign-Converter (a clean converter folder) and its .zip,
rem then converts one campaign from it to check nothing is missing.
cd /d "%~dp0.."
".venv\Scripts\python.exe" release\make_release.py --test %*
echo.
pause
