@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b %errorlevel%
cd /d "%~dp0"
if not exist build mkdir build
cl /nologo /std:c++20 /EHsc /O2 /DNOMINMAX /Fo:build\game_audio.obj /Fe:build\game_audio.exe game_audio.cpp /link mmdevapi.lib ole32.lib
if errorlevel 1 exit /b %errorlevel%
cl /nologo /std:c++20 /EHsc /O2 /DNOMINMAX /Fo:build\game_frames.obj /Fe:build\game_frames.exe game_frames.cpp /link user32.lib gdi32.lib d3d11.lib dxgi.lib winmm.lib
