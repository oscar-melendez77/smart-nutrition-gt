@echo off
REM ---------------------------------------------------------------------------
REM start_dagster.bat  -  double-click to start Dagster for Smart Nutrition
REM Then open http://localhost:3000 . Close this window (or Ctrl+C) to stop.
REM The daily schedule only runs while this window is open.
REM ---------------------------------------------------------------------------

REM Always work from the project folder (the folder of this file)
cd /d "%~dp0"

REM DAGSTER_HOME = where Dagster keeps run history and the schedule state
set "DAGSTER_HOME=%~dp0.dagster_home"
if not exist "%DAGSTER_HOME%" mkdir "%DAGSTER_HOME%"

REM Which Python: the project's .venv if it exists, otherwise the "py"
REM launcher, otherwise "python"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
echo Using Python: %PY%

REM "python -m dagster" works even when the Scripts folder is not on the PATH
%PY% -m dagster dev -f orchestration\definitions.py
pause
