@echo off
rem Drop a texture source folder (laid out like Data\Textures) on this file.
rem Changed PNG/TGA images are converted to DDS in Data\Textures until this window is closed.
"C:\Python314\python.exe" -B "%~dp0texsync.py" "%~1" "%~dp0..\..\Data\Textures" --watch
pause
