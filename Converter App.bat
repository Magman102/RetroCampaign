@echo off
rem The converter app: a page in your browser with every campaign, its options, a map
rem preview and Convert. Keep this window open while you use the app; close it to stop.
rem   "Converter App.bat" --port 8771     another port (default 8770)
rem convert.bat still works the old way.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m converter.app %*
echo.
pause
