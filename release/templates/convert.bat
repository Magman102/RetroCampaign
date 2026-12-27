@echo off
rem Converts a Retribution campaign into a RetroCampaign server mission.
rem   convert.bat                 menu with every campaign, then factions and weather
rem   convert.bat golan           menu filtered by a word
rem   convert.bat --factions      list every faction (convert.bat --factions russia: filtered)
rem   drop a campaign .yaml / .miz or a .retribution save on this file
rem In the faction lists: a number picks, text filters, * shows all again, Enter keeps
rem the campaign's own faction (shown in the prompt).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo The converter is not set up yet: double-click setup.bat first.
    echo.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m converter %*
echo.
pause
