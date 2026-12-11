@echo off
cd /d "%~dp0"
if exist "C:\Python314\python.exe" (
  "C:\Python314\python.exe" "%~dp0launch_walk_demo.py" --seconds 300
) else (
  py "%~dp0launch_walk_demo.py" --seconds 300
)
pause
