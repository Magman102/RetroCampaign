@echo off
rem RetroCampaign converter {VERSION}: first-time setup.
rem Makes a private Python 3.11 environment in .venv and installs what the converter
rem needs (requirements.txt, from PyPI). Run it once; run it again after an update.
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 goto :nopython
py -3.11 -c "import sys" >nul 2>nul
if errorlevel 1 goto :nopython

if not exist ".venv\Scripts\python.exe" (
    echo Making .venv with Python 3.11 ...
    py -3.11 -m venv .venv
    if errorlevel 1 goto :fail
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -c "import converter, dcs, lupa, shapely, pyproj, yaml; print('Setup OK. Double-click convert.bat to convert a campaign.')"
if errorlevel 1 goto :fail
echo.
pause
exit /b 0

:nopython
echo.
echo Python 3.11 was not found.
echo Install Python 3.11 (64-bit) from https://www.python.org/downloads/windows/
echo and tick "py launcher" during the install, then run setup.bat again.
echo.
pause
exit /b 1

:fail
echo.
echo Setup failed (see the messages above). Check the internet connection and run setup.bat again.
echo.
pause
exit /b 1
