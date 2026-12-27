@echo off
rem Drop one or more .miz files on this file: empties their Required Modules list
rem (the Mission Editor fills it again on every save of a mission with mod objects).
rem The original is kept as .miz.bak. Close the mission in DCS first.
cd /d "%~dp0"
".venv\Scripts\python.exe" tools\clear_required_modules.py %*
echo.
pause
