@echo off
cd /d "%~dp0"
"C:\Python314\python.exe" "%~dp0network_designer.py" %*
if errorlevel 1 pause
