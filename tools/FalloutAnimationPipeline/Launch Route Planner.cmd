@echo off
cd /d "%~dp0"
if exist "C:\Python314\pythonw.exe" (
  start "" "C:\Python314\pythonw.exe" "%~dp0route_planner.py" %*
) else (
  py "%~dp0route_planner.py" %*
)
