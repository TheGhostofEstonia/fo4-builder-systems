@echo off
cd /d "%~dp0"
if exist "C:\Python314\pythonw.exe" (
  start "" "C:\Python314\pythonw.exe" "%~dp0launch_rat_lab.py" %*
) else (
  py "%~dp0launch_rat_lab.py" %*
)
