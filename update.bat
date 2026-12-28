@echo off
rem Updates the converter from GitHub and rebuilds the Lua runtime.
rem   update.bat                 newest version of the branch you are on
rem   update.bat main            switch to main (stable), then update
rem   update.bat test/all-prs    switch to the test branch, then update
rem
rem Local commits are kept: GitHub's changes are merged in with them.
rem Uncommitted edits are set aside during the update and put back after.
setlocal EnableDelayedExpansion
cd /d "%~dp0"

rem Git: on PATH, or the standard install folder.
set "GIT=git"
where git >nul 2>nul || set "GIT=%ProgramFiles%\Git\cmd\git.exe"
if not "%GIT%"=="git" if not exist "%GIT%" (
    echo Git was not found. Install it from https://git-scm.com/download/win
    goto :end
)

rem A merge left half-done blocks everything else: say so plainly.
if exist ".git\MERGE_HEAD" (
    echo A merge is still unfinished in this folder.
    echo Finish it, or undo it with:  git merge --abort
    goto :end
)

echo Fetching from GitHub...
"%GIT%" fetch origin --prune || goto :failed

rem The built runtime is rebuilt below; drop the local copy so it never blocks a pull.
"%GIT%" checkout -- runtime/build/RetroCampaign.lua 2>nul

if not "%~1"=="" (
    echo Switching to %~1...
    "%GIT%" switch "%~1" || goto :failed
)

for /f "delims=" %%b in ('"%GIT%" branch --show-current') do set "BRANCH=%%b"
if "%BRANCH%"=="" (
    echo No branch is checked out. Run:  update.bat main   or   update.bat test/all-prs
    goto :end
)
for /f "delims=" %%h in ('"%GIT%" rev-parse HEAD') do set "OLD=%%h"

rem How far apart this folder and GitHub are.
set "AHEAD=0"
set "BEHIND=0"
for /f "tokens=1,2" %%a in ('"%GIT%" rev-list --left-right --count HEAD...origin/%BRANCH% 2^>nul') do (
    set "AHEAD=%%a"
    set "BEHIND=%%b"
)

if "%BEHIND%"=="0" (
    echo %BRANCH% already has everything from GitHub.
    if not "%AHEAD%"=="0" echo This folder has %AHEAD% commit^(s^) GitHub does not have yet.
    goto :rebuild
)

if "%AHEAD%"=="0" (
    echo Updating %BRANCH%: %BEHIND% new commit^(s^) from GitHub...
    "%GIT%" merge --ff-only --autostash origin/%BRANCH% || goto :failed
) else (
    echo Merging %BEHIND% commit^(s^) from GitHub with this folder's %AHEAD% own commit^(s^)...
    "%GIT%" merge --no-edit --autostash origin/%BRANCH% || goto :conflict
)

rem New Python packages, only when the requirements changed.
"%GIT%" diff --quiet %OLD% HEAD -- requirements.txt
if errorlevel 1 (
    echo Installing updated Python packages...
    ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || goto :failed
)

:rebuild
echo Rebuilding the runtime...
".venv\Scripts\python.exe" tools\build_runtime.py || goto :failed

rem Retribution and pydcs are not in git: say so when this version needs newer ones.
echo.
".venv\Scripts\python.exe" tools\update_retribution.py --check

echo.
"%GIT%" log -1 --format="Up to date: %BRANCH% at %%h  %%s (%%cr)"
goto :end

:conflict
echo.
echo GitHub's changes and this folder's commits clash in the files listed above.
echo Nothing was rebuilt. To go back to how it was, uncommitted edits included:
echo     git merge --abort
goto :end

:failed
echo.
echo Update stopped (see the message above). Nothing was rebuilt.
echo If git names local changes, they are uncommitted edits in this folder.

:end
echo.
pause
