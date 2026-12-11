@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b %errorlevel%
cd /d "%~dp0"
if not exist build mkdir build
if not exist stage\Data\F4SE\Plugins mkdir stage\Data\F4SE\Plugins
set "DVB=C:\Users\taavi\source\fo4-roadmap-work\devbench"
set "PKG=C:\Users\taavi\AppData\Local\.xmake\packages"
cl /nologo /std:c++latest /O2 /MD /Zi /EHsc /bigobj /MP2 /permissive- /Zc:preprocessor /Zc:enumTypes /Zc:templateScope /DNOMINMAX /DCOMMONLIB_OPTION_TOML=1 /DCOMMONLIB_RUNTIMECOUNT=3 /DSPDLOG_COMPILED_LIB /DSPDLOG_USE_STD_FORMAT /DSPDLOG_WCHAR_TO_UTF8_SUPPORT /D_WINSOCKAPI_ /I"%DVB%\lib\commonlibf4\include" /I"%DVB%\lib\commonlibf4\lib\commonlib-shared\include" /I"%PKG%\n\nlohmann_json\v3.12.0\ab8414047c424750bdc9d7a0ff7afdde\include" /I"%PKG%\s\spdlog\v1.16.0\a00973eadd5b46daa90f52a1637900d9\include" /I"%PKG%\t\toml11\v4.4.0\9cdf98c258664b4694910df7c5bf596f\include" /I"%DVB%\lib\commonlibf4\lib\dearmoddingui-api\include" /I"C:\Users\taavi\source\fo4cs-performance\extern\CommonLibF4\include" /Fo:build\ /Fd:build\compile.pdb /LD sky_cycle.cpp surface_fall.cpp /link /OUT:stage\Data\F4SE\Plugins\SafeHavenSky.dll /PDB:build\SafeHavenSky.pdb /IMPLIB:build\SafeHavenSky.lib /DEBUG /INCREMENTAL:NO /LIBPATH:"%DVB%\build\fallout4\windows\x64\releasedbg" /LIBPATH:"%PKG%\s\spdlog\v1.16.0\a00973eadd5b46daa90f52a1637900d9\lib" commonlibf4.lib commonlib-shared.lib spdlog.lib advapi32.lib bcrypt.lib d3d11.lib d3dcompiler.lib dbghelp.lib dxgi.lib ole32.lib shell32.lib user32.lib version.lib ws2_32.lib
exit /b %errorlevel%

