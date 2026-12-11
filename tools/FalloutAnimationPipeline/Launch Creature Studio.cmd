@echo off
cd /d "%~dp0"
if exist "C:\Python314\pythonw.exe" (
  start "" "C:\Python314\pythonw.exe" "%~dp0creature_studio.py" %*
) else (
  py "%~dp0creature_studio.py" %*
)
